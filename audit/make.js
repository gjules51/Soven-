const { chromium } = require('playwright');
const fs = require('fs');

const css = `
body{margin:0;font-family:Helvetica,Arial,sans-serif;background:#fff;color:#1a1a1a}
.wrap{padding:40px;width:1100px}
h1{font-size:30px;margin:0 0 6px}
.sub{color:#555;font-size:16px;margin-bottom:28px}
.row{display:flex;align-items:stretch;gap:0;margin-bottom:18px}
.box{border:2px solid #333;border-radius:10px;padding:14px 16px;font-size:15px;line-height:1.35;background:#f7f7f7;flex:1}
.box b{display:block;font-size:16px;margin-bottom:4px}
.yt{background:#ffecec;border-color:#c00}
.sec{background:#eef5ff;border-color:#2a5bd7}
.arrow{font-size:30px;align-self:center;padding:0 10px;color:#444}
.down{text-align:center;font-size:30px;color:#444;margin:-6px 0 6px}
.note{margin-top:22px;font-size:14px;color:#333;border-top:1px solid #ccc;padding-top:14px;line-height:1.5}
.step{display:flex;gap:14px;align-items:flex-start;margin-bottom:6px}
.num{min-width:38px;height:38px;border-radius:50%;background:#333;color:#fff;font-weight:bold;display:flex;align-items:center;justify-content:center;font-size:17px}
`;

const arch = `<div class="wrap">
<h1>SOVEN: Architecture</h1>
<div class="sub">Internal tool that uploads original Orthodox Christian videos to the owner's own YouTube channel (@lostsheepvision). Single user. Scope: youtube.upload only.</div>
<div class="row">
 <div class="box"><b>1. Scheduler</b>GitHub Actions job runs once a day.</div><div class="arrow">→</div>
 <div class="box"><b>2. Church calendar</b>Today's saints and scripture readings (orthocal.info, public data).</div><div class="arrow">→</div>
 <div class="box"><b>3. Script writing</b>Claude (Anthropic API) writes a short narration script.</div>
</div>
<div class="down">↓</div>
<div class="row">
 <div class="box"><b>6. Video assembly</b>FFmpeg combines voice, images and captions into an MP4.</div><div class="arrow">←</div>
 <div class="box"><b>5. Voice + visuals</b>OpenAI text-to-speech voice. Free-licensed icons (Wikimedia Commons) and stock footage, with credits.</div><div class="arrow">←</div>
 <div class="box"><b>4. Safety check</b>Scripture quoted exactly, length limits, blocked phrases. Failing scripts are not uploaded.</div>
</div>
<div class="down">↓</div>
<div class="row">
 <div class="box sec"><b>7. Credentials</b>OAuth client ID, client secret and refresh token stored as encrypted GitHub Actions secrets. Never logged or shared.</div><div class="arrow">→</div>
 <div class="box yt"><b>8. YouTube Data API v3</b>videos.insert with title, description, tags, AI disclosure (containsSyntheticMedia = true) and a scheduled publish time.</div><div class="arrow">→</div>
 <div class="box yt"><b>9. Owner's channel</b>@lostsheepvision. 3 Shorts per day, 1 longer video on Sundays.</div>
</div>
<div class="note"><b>Data handling:</b> the tool only uploads videos to the owner's own channel. It does not read, store or share any other YouTube user's data, and no other users sign in. API usage per day: about 4 uploads (~6,400 quota units), within the default 10,000 quota.</div>
</div>`;

const flow = `<div class="wrap">
<h1>SOVEN: User Flow</h1>
<div class="sub">There is one user: the channel owner. No public sign-up or login.</div>
${[
 ['One-time sign-in', 'The owner runs the login command on their own computer. Google\'s consent screen ("soven YouTube") asks for permission to upload videos (youtube.upload). The owner clicks Allow.'],
 ['Token saved securely', 'Google returns a refresh token. The owner stores it as an encrypted GitHub Actions secret together with the OAuth client ID and secret.'],
 ['Daily automatic run', 'Each day the scheduled job builds the videos (calendar → script → safety check → voice → visuals → MP4).'],
 ['Login check', 'Before making anything, the job confirms Google accepts the credentials. If not, the run stops and nothing is uploaded.'],
 ['Upload', 'Each approved video is uploaded with videos.insert as private with a publishAt time, marked as AI-assisted, with image credits in the description.'],
 ['Goes live', 'YouTube publishes each video at its scheduled time (spread through the day).'],
 ['Owner review', 'The owner can review, edit or delete any video in YouTube Studio, and can pause all uploads with a single on/off setting (SOVEN_CONTENT_PAUSED).'],
 ['Revoking access', 'The owner can remove access at any time at myaccount.google.com/permissions, which stops all uploads.'],
].map((s,i)=>`<div class="step"><div class="num">${i+1}</div><div class="box"><b>${s[0]}</b>${s[1]}</div></div>${i<7?'<div class="down" style="text-align:left;padding-left:8px;margin:-4px 0 0">↓</div>':''}`).join('')}
</div>`;

const esc = s => s.replace(/&/g,'&amp;').replace(/</g,'&lt;');
const code = fs.readFileSync('/home/user/soven-/soven/content/youtube_uploader.py','utf8');
const script = `<div style="font-family:Helvetica,Arial;padding:10px">
<h2 style="margin:0 0 4px">SOVEN upload script: soven/content/youtube_uploader.py</h2>
<p style="font-size:12px;color:#444;margin:0 0 10px">Complete, working upload script used by the daily job (python -m soven.content.daily_run). Uses the official google-api-python-client with the youtube.upload scope. Credentials come from encrypted environment secrets and are never printed.</p>
<pre style="font-size:9.5px;line-height:1.3;white-space:pre-wrap;border:1px solid #ccc;padding:10px;background:#fafafa">${esc(code)}</pre></div>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1180, height: 800 }, deviceScaleFactor: 2 });
  for (const [name, html] of [['architecture-diagram', arch], ['user-flow-diagram', flow]]) {
    await p.setContent(`<style>${css}</style>${html}`);
    await p.locator('.wrap').screenshot({ path: `${name}.png` });
  }
  await p.setContent(script);
  await p.pdf({ path: 'upload-script.pdf', format: 'Letter', margin: { top: '0.5in', bottom: '0.5in', left: '0.5in', right: '0.5in' } });
  await b.close();
})();
