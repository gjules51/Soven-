const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1.5 });
  await p.setContent(`<style>body{margin:0;font-family:Helvetica,Arial;background:#fff;color:#1a1a1a}
  .w{display:flex;gap:28px;padding:28px;width:1544px}
  img{width:900px;border:1px solid #ccc;border-radius:6px}
  .c{flex:1} h1{font-size:26px;margin:0 0 14px} .s{border:2px solid #333;border-radius:10px;padding:14px 16px;margin-bottom:14px;font-size:16px;line-height:1.4;background:#f7f7f7}
  .s b{display:block;font-size:17px;margin-bottom:4px} code{background:#eee;padding:1px 4px;border-radius:4px;font-size:14px}</style>
  <div class="w"><img src="data:image/png;base64,${require('fs').readFileSync('consent-crop.png').toString('base64')}">
  <div class="c"><h1>Soven Uploader: OAuth flow</h1>
  <div class="s"><b>1. Consent screen</b>The owner signs in once with Google (left) and approves access for their own channel. Email hidden for privacy. The app was later renamed from "soven YouTube" to "Soven Uploader" to follow YouTube branding rules.</div>
  <div class="s"><b>2. Scope requested</b>Only <code>https://www.googleapis.com/auth/youtube.upload</code> (upload videos). No read access to account data, comments, analytics or other users.</div>
  <div class="s"><b>3. Token storage</b>The refresh token is stored as an encrypted GitHub Actions secret. It is never logged or shared.</div>
  <div class="s"><b>4. Revocation</b>The owner can remove access any time at <code>myaccount.google.com/permissions</code> → Soven Uploader → Remove access. Uploads stop immediately. Uploads can also be paused with the SOVEN_CONTENT_PAUSED setting.</div>
  </div></div>`);
  await p.locator('.w').screenshot({ path: 'oauth-flow.png' });
  await b.close();
})();
