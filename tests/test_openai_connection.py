
from soven.openai_provider import OpenAIProvider


def main():
    provider = OpenAIProvider()

    print("Sending first request to OpenAI...")

    response = provider.generate_response(
        "Reply with exactly: SOVEN IS ONLINE"
    )

    print("\nOpenAI response:")
    print(response)


if __name__ == "__main__":
    main()
