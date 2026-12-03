
"""
SOVEN Agent Orchestrator

Registers specialized agents, manages permissions,
coordinates task dispatch, and performs persistent
agent-to-agent handoffs and controlled agent chains.
"""

import json
import uuid
from datetime import datetime, timezone

from soven.base_agent import BaseAgent
from soven.agent_registry import AgentRegistry
from soven.agent_permissions import AgentPermissionManager


class TaskAgent(BaseAgent):

    def execute(self, prompt, runtime, context=None):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string.")

        context = context or {}
        task_type = context.get("task_type")

        if not task_type:
            raise ValueError("Task type is required.")

        if not self.supports_task(task_type):
            raise ValueError(
                f"Agent {self.agent_id} does not support {task_type}."
            )

        return runtime.ask(
            task_type=task_type,
            prompt=prompt,
            use_memory=context.get("use_memory", True),
        )


class AgentOrchestrator:

    def __init__(
        self,
        runtime,
        registry=None,
        permission_manager=None,
    ):
        if runtime is None:
            raise ValueError("Runtime is required.")

        self.runtime = runtime
        self.registry = registry or AgentRegistry()
        self.permission_manager = (
            permission_manager or AgentPermissionManager()
        )

    # --------------------------------------------------
    # DEFAULT AGENTS
    # --------------------------------------------------

    def register_default_agents(self):
        agents = [
            TaskAgent(
                agent_id="development",
                name="Development Agent",
                description="Handles software development and coding tasks.",
                supported_tasks=["coding"],
                capabilities=["code", "debugging", "refactoring"],
                priority=10,
            ),
            TaskAgent(
                agent_id="research",
                name="Research Agent",
                description="Handles research, investigation, and evidence analysis.",
                supported_tasks=["research"],
                capabilities=["research", "analysis", "summarization"],
                priority=10,
            ),
            TaskAgent(
                agent_id="content",
                name="Content Agent",
                description="Handles social media and content creation tasks.",
                supported_tasks=["social"],
                capabilities=["captions", "hashtags", "content_strategy"],
                priority=10,
            ),
            TaskAgent(
                agent_id="multimodal",
                name="Multimodal Agent",
                description="Handles image, audio, video, and visual analysis tasks.",
                supported_tasks=["multimodal"],
                capabilities=["image_analysis", "audio", "video"],
                priority=10,
            ),
            TaskAgent(
                agent_id="reasoning",
                name="Reasoning Agent",
                description="Handles planning, problem solving, and strategic reasoning.",
                supported_tasks=["reasoning"],
                capabilities=["planning", "logic", "decision_support"],
                priority=10,
            ),
        ]

        registered = []

        for agent in agents:
            if agent.agent_id not in self.registry.list_agents():
                self.registry.register_agent(agent)
                registered.append(agent.agent_id)

            if agent.agent_id not in self.permission_manager.policies:
                self._register_default_permissions(agent.agent_id)

        return registered

    def _register_default_permissions(self, agent_id):
        policies = {
            "development": {
                "allowed": [
                    "read_project",
                    "run_tests",
                    "edit_code",
                    "delegate_task",
                    "receive_task",
                ],
                "approval": ["edit_code"],
            },
            "research": {
                "allowed": [
                    "search_web",
                    "read_sources",
                    "summarize_sources",
                    "delegate_task",
                    "receive_task",
                ],
                "approval": [],
            },
            "content": {
                "allowed": [
                    "draft_content",
                    "analyze_content",
                    "publish_content",
                    "delegate_task",
                    "receive_task",
                ],
                "approval": ["publish_content"],
            },
            "multimodal": {
                "allowed": [
                    "analyze_image",
                    "analyze_audio",
                    "analyze_video",
                    "delegate_task",
                    "receive_task",
                ],
                "approval": [],
            },
            "reasoning": {
                "allowed": [
                    "create_plan",
                    "analyze_decision",
                    "delegate_task",
                    "receive_task",
                ],
                "approval": [],
            },
        }

        policy = policies.get(agent_id)

        if policy is None:
            return

        self.permission_manager.register_agent(
            agent_id=agent_id,
            allowed_actions=policy["allowed"],
            approval_required_actions=policy["approval"],
        )

    # --------------------------------------------------
    # PERMISSION GATE
    # --------------------------------------------------

    def check_permission(self, agent_id, action, approved=False):
        if agent_id not in self.registry.list_agents():
            return {
                "agent_id": agent_id,
                "action": action,
                "allowed": False,
                "requires_approval": False,
                "reason": "Agent is not registered.",
            }

        return self.permission_manager.check_permission(
            agent_id=agent_id,
            action=action,
            approved=approved,
        )

    def authorize_action(self, agent_id, action, approved=False):
        result = self.check_permission(
            agent_id=agent_id,
            action=action,
            approved=approved,
        )

        if not result["allowed"]:
            raise PermissionError(result["reason"])

        return result

    def get_permission_policies(self):
        return self.permission_manager.list_policies()

    # --------------------------------------------------
    # TASK DISPATCH
    # --------------------------------------------------

    def dispatch(
        self,
        prompt,
        task_type=None,
        use_memory=True,
        context=None,
    ):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string.")

        classification = self.runtime.task_selector.classify(prompt)
        selected_task = task_type or classification["task_type"]

        valid_tasks = self.runtime.router.routing_rules.keys()

        if selected_task not in valid_tasks:
            raise ValueError(f"Unsupported task type: {selected_task}")

        matching_agents = self.registry.find_by_task(selected_task)

        if not matching_agents:
            raise ValueError(
                f"No agent registered for task: {selected_task}"
            )

        agent = matching_agents[0]

        execution_context = dict(context or {})
        execution_context.update({
            "task_type": selected_task,
            "use_memory": use_memory,
            "classification": classification,
        })

        response = agent.execute(
            prompt=prompt,
            runtime=self.runtime,
            context=execution_context,
        )

        return {
            "task_type": selected_task,
            "classification": classification,
            "agent_id": agent.agent_id,
            "agent_name": agent.name,
            "response": response,
        }

    # --------------------------------------------------
    # HANDOFF SUPPORT
    # --------------------------------------------------

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    def _validate_agent(self, agent_id):
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("Agent ID must be a non-empty string.")

        agent_id = agent_id.strip()

        if agent_id not in self.registry.list_agents():
            raise ValueError(f"Agent is not registered: {agent_id}")

        return agent_id

    def handoff(
        self,
        task_id,
        from_agent,
        to_agent,
        prompt,
        task_type=None,
        use_memory=True,
        approved=False,
    ):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Handoff prompt must be non-empty.")

        from_agent = self._validate_agent(from_agent)
        to_agent = self._validate_agent(to_agent)

        if from_agent == to_agent:
            raise ValueError("An agent cannot hand off work to itself.")

        target_agent = self.registry.get_agent(to_agent)

        classification = self.runtime.task_selector.classify(prompt)
        selected_task = task_type or classification["task_type"]

        if selected_task not in self.runtime.router.routing_rules:
            raise ValueError(
                f"Unsupported handoff task type: {selected_task}"
            )

        if not target_agent.supports_task(selected_task):
            raise ValueError(
                f"Agent '{to_agent}' does not support "
                f"task type '{selected_task}'."
            )

        task = self.runtime.get_shared_task(task_id, from_agent)

        if task["status"] in {"completed", "failed"}:
            raise ValueError("Cannot hand off work on a finished task.")

        if to_agent not in task["participants"]:
            raise PermissionError(
                f"Agent '{to_agent}' is not a participant in this task."
            )

        self.authorize_action(
            from_agent,
            "delegate_task",
            approved=approved,
        )

        self.authorize_action(
            to_agent,
            "receive_task",
        )

        shared_context = self.runtime.read_task_context(
            task_id,
            from_agent,
        )

        history_record = self.runtime.handoff_history.start_handoff(
            task_id=task_id,
            from_agent=from_agent,
            to_agent=to_agent,
            task_type=selected_task,
            prompt=prompt.strip(),
        )

        handoff_id = history_record["handoff_id"]
        started_at = history_record["created_at"]

        handoff_record = {
            "handoff_id": handoff_id,
            "from_agent": from_agent,
            "to_agent": to_agent,
            "prompt": prompt.strip(),
            "task_type": selected_task,
            "status": "in_progress",
            "created_at": started_at,
        }

        try:
            self.runtime.write_task_context(
                task_id,
                from_agent,
                "last_handoff",
                handoff_record,
            )

            self.runtime.add_task_note(
                task_id,
                from_agent,
                f"Handoff initiated: {from_agent} -> {to_agent}",
            )

            execution_context = {
                "task_type": selected_task,
                "use_memory": use_memory,
                "shared_task_id": task_id,
                "shared_context": shared_context,
                "handoff_from": from_agent,
                "handoff_id": handoff_id,
                "classification": classification,
            }

            response = target_agent.execute(
                prompt=prompt.strip(),
                runtime=self.runtime,
                context=execution_context,
            )

            completed_at = self._timestamp()

            completed_record = {
                "handoff_id": handoff_id,
                "from_agent": from_agent,
                "to_agent": to_agent,
                "prompt": prompt.strip(),
                "task_type": selected_task,
                "response": response,
                "status": "completed",
                "created_at": started_at,
                "completed_at": completed_at,
            }

            self.runtime.write_task_context(
                task_id,
                to_agent,
                "last_handoff",
                completed_record,
            )

            self.runtime.write_task_context(
                task_id,
                to_agent,
                "handoff_result",
                completed_record,
            )

            self.runtime.add_task_note(
                task_id,
                to_agent,
                f"Handoff completed: {to_agent} -> {from_agent}",
            )

            self.runtime.handoff_history.complete_handoff(
                handoff_id,
                response,
            )

            return {
                "handoff_id": handoff_id,
                "task_id": task_id,
                "from_agent": from_agent,
                "to_agent": to_agent,
                "task_type": selected_task,
                "status": "completed",
                "response": response,
            }

        except Exception as error:
            failed_at = self._timestamp()

            failed_record = {
                "handoff_id": handoff_id,
                "from_agent": from_agent,
                "to_agent": to_agent,
                "task_type": selected_task,
                "status": "failed",
                "error_type": type(error).__name__,
                "created_at": started_at,
                "failed_at": failed_at,
            }

            try:
                self.runtime.write_task_context(
                    task_id,
                    from_agent,
                    "last_handoff",
                    failed_record,
                )

                self.runtime.add_task_note(
                    task_id,
                    from_agent,
                    f"Handoff failed: {type(error).__name__}",
                )
            except Exception:
                pass

            try:
                self.runtime.handoff_history.fail_handoff(
                    handoff_id,
                    type(error).__name__,
                )
            except Exception:
                pass

            raise

    # --------------------------------------------------
    # CONTROLLED AGENT CHAIN
    # --------------------------------------------------

    def run_agent_chain(
        self,
        task_id,
        lead_agent,
        specialist_agent,
        original_prompt,
        specialist_prompt,
        lead_task_type="coding",
        specialist_task_type="research",
        use_memory=True,
        approved=False,
    ):
        """
        Execute a controlled two-agent collaboration.

        1. The lead agent owns the original task.
        2. The specialist receives a delegated task.
        3. The specialist's response is returned to the lead.
        4. The lead resumes work using those findings.
        5. The chain result is saved in shared task context.

        This operation is synchronous. It does not create
        background workers or autonomous agent loops.
        """

        if not isinstance(original_prompt, str) or not original_prompt.strip():
            raise ValueError("Original prompt must be non-empty.")

        if not isinstance(specialist_prompt, str) or not specialist_prompt.strip():
            raise ValueError("Specialist prompt must be non-empty.")

        lead_agent = self._validate_agent(lead_agent)
        specialist_agent = self._validate_agent(specialist_agent)

        if lead_agent == specialist_agent:
            raise ValueError("Lead and specialist must be different agents.")

        lead = self.registry.get_agent(lead_agent)

        if not lead.supports_task(lead_task_type):
            raise ValueError(
                f"Lead agent '{lead_agent}' does not support "
                f"'{lead_task_type}'."
            )

        if not isinstance(lead_task_type, str) or not lead_task_type.strip():
            raise ValueError("Lead task type must be non-empty.")

        if not isinstance(specialist_task_type, str) or not specialist_task_type.strip():
            raise ValueError("Specialist task type must be non-empty.")

        task = self.runtime.get_shared_task(task_id, lead_agent)

        if task["status"] in {"completed", "failed"}:
            raise ValueError("Cannot run a chain on a finished task.")

        if specialist_agent not in task["participants"]:
            raise PermissionError(
                f"Specialist '{specialist_agent}' is not a task participant."
            )

        chain_id = str(uuid.uuid4())
        started_at = self._timestamp()

        chain_record = {
            "chain_id": chain_id,
            "task_id": task_id,
            "lead_agent": lead_agent,
            "specialist_agent": specialist_agent,
            "lead_task_type": lead_task_type,
            "specialist_task_type": specialist_task_type,
            "status": "in_progress",
            "original_prompt": original_prompt.strip(),
            "started_at": started_at,
        }

        self.runtime.write_task_context(
            task_id,
            lead_agent,
            "agent_chain",
            chain_record,
        )

        self.runtime.add_task_note(
            task_id,
            lead_agent,
            f"Agent chain started: {lead_agent} -> {specialist_agent}",
        )

        try:
            # Step 1: Delegate specialist work.
            handoff_result = self.handoff(
                task_id=task_id,
                from_agent=lead_agent,
                to_agent=specialist_agent,
                prompt=specialist_prompt.strip(),
                task_type=specialist_task_type,
                use_memory=use_memory,
                approved=approved,
            )

            if handoff_result["status"] != "completed":
                raise RuntimeError("Specialist handoff did not complete.")

            specialist_response = handoff_result["response"]

            # Step 2: Build a continuation prompt that includes
            # the original objective and the specialist's findings.
            findings_text = json.dumps(
                specialist_response,
                ensure_ascii=False,
                indent=2,
                default=str,
            )

            continuation_prompt = (
                "Continue the original task using the specialist's findings.\n\n"
                "ORIGINAL OBJECTIVE:\n"
                f"{original_prompt.strip()}\n\n"
                "SPECIALIST FINDINGS:\n"
                f"{findings_text}\n\n"
                "INSTRUCTIONS:\n"
                "Incorporate the findings into your work. "
                "Identify relevant implications, resolve any conflicts, "
                "and produce the next result for the original objective."
            )

            # Step 3: The lead agent resumes the original task.
            lead_context = {
                "task_type": lead_task_type,
                "use_memory": use_memory,
                "shared_task_id": task_id,
                "chain_id": chain_id,
                "specialist_agent": specialist_agent,
                "specialist_response": specialist_response,
                "handoff_id": handoff_result["handoff_id"],
            }

            lead_response = lead.execute(
                prompt=continuation_prompt,
                runtime=self.runtime,
                context=lead_context,
            )

            # Step 4: Save the complete chain result.
            completed_at = self._timestamp()

            completed_chain = {
                **chain_record,
                "status": "completed",
                "handoff_id": handoff_result["handoff_id"],
                "specialist_response": specialist_response,
                "lead_response": lead_response,
                "completed_at": completed_at,
            }

            self.runtime.write_task_context(
                task_id,
                lead_agent,
                "agent_chain",
                completed_chain,
            )

            self.runtime.write_task_context(
                task_id,
                lead_agent,
                "chain_result",
                {
                    "chain_id": chain_id,
                    "status": "completed",
                    "lead_agent": lead_agent,
                    "specialist_agent": specialist_agent,
                    "handoff_id": handoff_result["handoff_id"],
                    "specialist_response": specialist_response,
                    "lead_response": lead_response,
                    "completed_at": completed_at,
                },
            )

            self.runtime.add_task_note(
                task_id,
                lead_agent,
                f"Agent chain completed: {specialist_agent} returned findings to {lead_agent}",
            )

            return {
                "chain_id": chain_id,
                "task_id": task_id,
                "status": "completed",
                "lead_agent": lead_agent,
                "specialist_agent": specialist_agent,
                "handoff_id": handoff_result["handoff_id"],
                "specialist_response": specialist_response,
                "lead_response": lead_response,
            }

        except Exception as error:
            failed_chain = {
                **chain_record,
                "status": "failed",
                "error_type": type(error).__name__,
                "error_message": str(error),
                "failed_at": self._timestamp(),
            }

            try:
                self.runtime.write_task_context(
                    task_id,
                    lead_agent,
                    "agent_chain",
                    failed_chain,
                )

                self.runtime.add_task_note(
                    task_id,
                    lead_agent,
                    f"Agent chain failed: {type(error).__name__}",
                )
            except Exception:
                pass

            raise


    # --------------------------------------------------
    # BOUNDED MULTI-AGENT SEQUENCE
    # --------------------------------------------------

    def _save_agent_sequence(self, task_id, lead_agent, sequence_record):
        self.runtime.write_task_context(
            task_id,
            lead_agent,
            "agent_sequence",
            sequence_record,
        )

    def _continue_agent_sequence(
        self,
        task_id,
        lead_agent,
        sequence_record,
        use_memory=True,
        approved=False,
    ):
        """Continue a persisted sequence, skipping completed specialist steps."""
        lead = self.registry.get_agent(lead_agent)
        steps = sequence_record.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ValueError("Persisted sequence has no valid steps.")

        completed_results = [
            {
                "step": index,
                "agent_id": step["agent_id"],
                "task_type": step["task_type"],
                "handoff_id": step.get("handoff_id"),
                "status": "completed",
                "response": step.get("response"),
            }
            for index, step in enumerate(steps, start=1)
            if step.get("status") == "completed"
        ]

        sequence_record["status"] = "in_progress"
        sequence_record["updated_at"] = self._timestamp()
        sequence_record.pop("error_type", None)
        sequence_record.pop("error_message", None)
        sequence_record.pop("failed_at", None)
        self._save_agent_sequence(task_id, lead_agent, sequence_record)

        try:
            for index, step in enumerate(steps, start=1):
                if step.get("status") == "completed":
                    continue

                # A step left in_progress by an interrupted process is retried.
                step["status"] = "in_progress"
                step["attempts"] = int(step.get("attempts", 0)) + 1
                step["started_at"] = self._timestamp()
                step.pop("error_type", None)
                step.pop("error_message", None)
                sequence_record["current_step"] = index
                sequence_record["steps"] = steps
                sequence_record["updated_at"] = self._timestamp()
                self._save_agent_sequence(task_id, lead_agent, sequence_record)

                try:
                    handoff_result = self.handoff(
                        task_id=task_id,
                        from_agent=lead_agent,
                        to_agent=step["agent_id"],
                        prompt=step["prompt"],
                        task_type=step["task_type"],
                        use_memory=use_memory,
                        approved=approved,
                    )
                    if handoff_result.get("status") != "completed":
                        raise RuntimeError(
                            f"Specialist handoff {index} did not complete."
                        )

                    step.update({
                        "status": "completed",
                        "handoff_id": handoff_result["handoff_id"],
                        "response": handoff_result["response"],
                        "completed_at": self._timestamp(),
                    })
                    completed_results.append({
                        "step": index,
                        "agent_id": step["agent_id"],
                        "task_type": step["task_type"],
                        "handoff_id": handoff_result["handoff_id"],
                        "status": "completed",
                        "response": handoff_result["response"],
                    })
                    sequence_record["completed_handoffs"] = len(completed_results)
                    sequence_record["steps"] = steps
                    sequence_record["updated_at"] = self._timestamp()
                    self._save_agent_sequence(task_id, lead_agent, sequence_record)

                except Exception as error:
                    step.update({
                        "status": "failed",
                        "error_type": type(error).__name__,
                        "error_message": str(error),
                        "failed_at": self._timestamp(),
                    })
                    sequence_record["steps"] = steps
                    sequence_record["completed_handoffs"] = len(completed_results)
                    sequence_record["status"] = "failed"
                    sequence_record["error_type"] = type(error).__name__
                    sequence_record["error_message"] = str(error)
                    sequence_record["failed_at"] = self._timestamp()
                    self._save_agent_sequence(task_id, lead_agent, sequence_record)
                    self.runtime.add_task_note(
                        task_id,
                        lead_agent,
                        f"Agent sequence step {index} failed: {type(error).__name__}",
                    )
                    raise

            # The lead continuation is independently tracked so a failure here
            # can be resumed without rerunning already completed specialists.
            if sequence_record.get("lead_status") != "completed":
                specialist_results_text = json.dumps(
                    completed_results,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
                continuation_prompt = (
                    "Continue the original task using the specialist results.\n\n"
                    "ORIGINAL OBJECTIVE:\n"
                    f"{sequence_record['original_prompt']}\n\n"
                    "SPECIALIST RESULTS:\n"
                    f"{specialist_results_text}\n\n"
                    "INSTRUCTIONS:\n"
                    "Incorporate the relevant findings from every specialist. "
                    "Identify conflicts or gaps between their results, resolve "
                    "them where possible, and produce the next result for the "
                    "original objective."
                )
                sequence_record["lead_status"] = "in_progress"
                sequence_record["updated_at"] = self._timestamp()
                self._save_agent_sequence(task_id, lead_agent, sequence_record)

                try:
                    lead_response = lead.execute(
                        prompt=continuation_prompt,
                        runtime=self.runtime,
                        context={
                            "task_type": sequence_record["lead_task_type"],
                            "use_memory": use_memory,
                            "shared_task_id": task_id,
                            "sequence_id": sequence_record["sequence_id"],
                            "specialist_results": completed_results,
                            "handoff_ids": [
                                item["handoff_id"] for item in completed_results
                            ],
                        },
                    )
                    sequence_record["lead_response"] = lead_response
                    sequence_record["lead_status"] = "completed"
                    sequence_record["lead_completed_at"] = self._timestamp()
                except Exception as error:
                    sequence_record["lead_status"] = "failed"
                    sequence_record["lead_error_type"] = type(error).__name__
                    sequence_record["lead_error_message"] = str(error)
                    sequence_record["status"] = "failed"
                    sequence_record["error_type"] = type(error).__name__
                    sequence_record["error_message"] = str(error)
                    sequence_record["failed_at"] = self._timestamp()
                    self._save_agent_sequence(task_id, lead_agent, sequence_record)
                    raise
            else:
                lead_response = sequence_record.get("lead_response")

            completed_at = self._timestamp()
            sequence_record.update({
                "status": "completed",
                "completed_handoffs": len(completed_results),
                "specialist_results": completed_results,
                "lead_response": lead_response,
                "completed_at": completed_at,
                "updated_at": completed_at,
            })
            self._save_agent_sequence(task_id, lead_agent, sequence_record)

            sequence_result = {
                "sequence_id": sequence_record["sequence_id"],
                "task_id": task_id,
                "status": "completed",
                "lead_agent": lead_agent,
                "specialist_results": completed_results,
                "lead_response": lead_response,
                "completed_at": completed_at,
            }
            self.runtime.write_task_context(
                task_id,
                lead_agent,
                "sequence_result",
                sequence_result,
            )
            self.runtime.add_task_note(
                task_id,
                lead_agent,
                f"Agent sequence completed: {len(completed_results)} "
                "specialist handoff(s) returned to lead",
            )
            return sequence_result

        except Exception as error:
            if sequence_record.get("status") != "failed":
                sequence_record["status"] = "failed"
                sequence_record["error_type"] = type(error).__name__
                sequence_record["error_message"] = str(error)
                sequence_record["failed_at"] = self._timestamp()
            sequence_record["steps"] = steps
            sequence_record["completed_handoffs"] = len(completed_results)
            sequence_record["specialist_results"] = completed_results
            sequence_record["updated_at"] = self._timestamp()
            try:
                self._save_agent_sequence(task_id, lead_agent, sequence_record)
                self.runtime.add_task_note(
                    task_id,
                    lead_agent,
                    f"Agent sequence failed: {type(error).__name__}; "
                    f"{len(completed_results)} handoff(s) completed",
                )
            except Exception:
                pass
            raise

    def run_agent_sequence(
        self,
        task_id,
        lead_agent,
        original_prompt,
        specialist_steps,
        lead_task_type="coding",
        use_memory=True,
        approved=False,
        max_handoffs=3,
        allow_repeated_agents=False,
    ):
        """Create and execute a persisted, bounded specialist sequence."""
        if not isinstance(original_prompt, str) or not original_prompt.strip():
            raise ValueError("Original prompt must be non-empty.")
        if not isinstance(lead_task_type, str) or not lead_task_type.strip():
            raise ValueError("Lead task type must be non-empty.")
        if isinstance(max_handoffs, bool) or not isinstance(max_handoffs, int):
            raise ValueError("max_handoffs must be an integer.")
        if max_handoffs < 1 or max_handoffs > 10:
            raise ValueError("max_handoffs must be between 1 and 10.")
        if not isinstance(allow_repeated_agents, bool):
            raise ValueError("allow_repeated_agents must be a boolean.")
        if not isinstance(specialist_steps, list) or not specialist_steps:
            raise ValueError("specialist_steps must be a non-empty list.")
        if len(specialist_steps) > max_handoffs:
            raise ValueError(
                f"Sequence contains {len(specialist_steps)} handoffs, "
                f"exceeding the limit of {max_handoffs}."
            )

        lead_agent = self._validate_agent(lead_agent)
        lead = self.registry.get_agent(lead_agent)
        if not lead.supports_task(lead_task_type.strip()):
            raise ValueError(
                f"Lead agent '{lead_agent}' does not support '{lead_task_type}'."
            )
        task = self.runtime.get_shared_task(task_id, lead_agent)
        if task["status"] in {"completed", "failed"}:
            raise ValueError("Cannot run a sequence on a finished task.")

        validated_steps = []
        seen_agents = set()
        for index, step in enumerate(specialist_steps, start=1):
            if not isinstance(step, dict):
                raise ValueError(f"Specialist step {index} must be a dictionary.")
            specialist_agent = self._validate_agent(step.get("agent_id"))
            prompt = step.get("prompt")
            task_type = step.get("task_type")
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError(f"Specialist step {index} requires a non-empty prompt.")
            if not isinstance(task_type, str) or not task_type.strip():
                raise ValueError(f"Specialist step {index} requires a non-empty task_type.")
            if specialist_agent == lead_agent:
                raise ValueError("The lead agent cannot also be a specialist in its sequence.")
            if specialist_agent in seen_agents and not allow_repeated_agents:
                raise ValueError(f"Duplicate specialist '{specialist_agent}' is not allowed.")
            if specialist_agent not in task["participants"]:
                raise PermissionError(
                    f"Specialist '{specialist_agent}' is not a task participant."
                )
            specialist = self.registry.get_agent(specialist_agent)
            if not specialist.supports_task(task_type.strip()):
                raise ValueError(
                    f"Agent '{specialist_agent}' does not support task type '{task_type}'."
                )
            if task_type.strip() not in self.runtime.router.routing_rules:
                raise ValueError(f"Unsupported specialist task type: {task_type}")
            seen_agents.add(specialist_agent)
            validated_steps.append({
                "agent_id": specialist_agent,
                "prompt": prompt.strip(),
                "task_type": task_type.strip(),
                "status": "pending",
                "attempts": 0,
            })

        sequence_record = {
            "sequence_id": str(uuid.uuid4()),
            "task_id": task_id,
            "lead_agent": lead_agent,
            "lead_task_type": lead_task_type.strip(),
            "status": "created",
            "original_prompt": original_prompt.strip(),
            "use_memory": bool(use_memory),
            "max_handoffs": max_handoffs,
            "allow_repeated_agents": allow_repeated_agents,
            "planned_handoffs": len(validated_steps),
            "completed_handoffs": 0,
            "steps": validated_steps,
            "lead_status": "pending",
            "started_at": self._timestamp(),
        }
        self._save_agent_sequence(task_id, lead_agent, sequence_record)
        self.runtime.add_task_note(
            task_id,
            lead_agent,
            f"Agent sequence created: {lead_agent}, "
            f"{len(validated_steps)} specialist handoff(s)",
        )
        return self._continue_agent_sequence(
            task_id=task_id,
            lead_agent=lead_agent,
            sequence_record=sequence_record,
            use_memory=use_memory,
            approved=approved,
        )

    def resume_agent_sequence(
        self,
        task_id,
        lead_agent,
        sequence_id=None,
        use_memory=None,
        approved=False,
    ):
        """Resume a failed or interrupted sequence without rerunning completed steps."""
        lead_agent = self._validate_agent(lead_agent)
        task = self.runtime.get_shared_task(task_id, lead_agent)
        if task["status"] in {"completed", "failed"}:
            raise ValueError("Cannot resume a sequence on a finished task.")

        sequence_record = self.runtime.read_task_context(
            task_id,
            lead_agent,
            "agent_sequence",
        )
        if not isinstance(sequence_record, dict):
            raise ValueError("No persisted agent sequence was found for this task.")
        if sequence_id is not None and sequence_record.get("sequence_id") != sequence_id:
            raise ValueError("The supplied sequence_id does not match the saved sequence.")
        if sequence_record.get("lead_agent") != lead_agent:
            raise PermissionError("Only the sequence's lead agent can resume it.")
        if sequence_record.get("status") == "completed":
            raise ValueError("This agent sequence is already completed.")
        if sequence_record.get("status") not in {"created", "in_progress", "failed"}:
            raise ValueError("The saved sequence is not in a resumable state.")

        saved_max = sequence_record.get("max_handoffs")
        steps = sequence_record.get("steps")
        if (
            isinstance(saved_max, bool)
            or not isinstance(saved_max, int)
            or saved_max < 1
            or saved_max > 10
            or not isinstance(steps, list)
            or not steps
            or len(steps) > saved_max
        ):
            raise ValueError("The persisted sequence plan failed validation.")

        # Revalidate every saved step against current registration, task scope,
        # task capability, and routing configuration before executing anything.
        for index, step in enumerate(steps, start=1):
            if not isinstance(step, dict):
                raise ValueError(f"Persisted specialist step {index} is invalid.")
            agent_id = self._validate_agent(step.get("agent_id"))
            if agent_id == lead_agent:
                raise ValueError("Persisted sequence contains lead self-delegation.")
            if agent_id not in task["participants"]:
                raise PermissionError(
                    f"Specialist '{agent_id}' is no longer a task participant."
                )
            if not isinstance(step.get("prompt"), str) or not step["prompt"].strip():
                raise ValueError(f"Persisted specialist step {index} has no prompt.")
            specialist = self.registry.get_agent(agent_id)
            task_type = step.get("task_type")
            if not isinstance(task_type, str) or not specialist.supports_task(task_type):
                raise ValueError(f"Persisted specialist step {index} has an invalid task type.")
            if task_type not in self.runtime.router.routing_rules:
                raise ValueError(f"Persisted specialist step {index} uses an unsupported task type.")
            if step.get("status") not in {"pending", "in_progress", "completed", "failed"}:
                raise ValueError(f"Persisted specialist step {index} has an invalid status.")

        if use_memory is None:
            use_memory = sequence_record.get("use_memory", True)
        return self._continue_agent_sequence(
            task_id=task_id,
            lead_agent=lead_agent,
            sequence_record=sequence_record,
            use_memory=use_memory,
            approved=approved,
        )

    # --------------------------------------------------
    # AGENT INFORMATION
    # --------------------------------------------------

    def list_agents(self):
        return self.registry.list_agents()

    def get_agent_information(self):
        return self.registry.get_agent_information()
