import { timingSafeEqual } from "node:crypto";
import { type NextRequest, NextResponse } from "next/server";

/**
 * The door for `start.py --invite`. Every request that comes over the internet needs the key from a doctor's private link, first as
 * /invite#key and then as a cookie. The keys are new each time the app starts. Without `--invite` this does nothing.
 */
const keys = (process.env.GPAI_INVITES ?? "").split(",").filter(Boolean).map((k) => Buffer.from(k));
const COOKIE = "__Host-gpai-invite";
const LOCAL = ["localhost:3000", "127.0.0.1:3000"];

const known = (key: string | undefined) => {
  const given = Buffer.from(key ?? "");
  return keys.some((k) => k.length === given.length && timingSafeEqual(k, given));
};
const page = (status: number, title: string, body: string) => new NextResponse(
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="robots" content="noindex"><title>GP-AI</title>
<body style="font:18px/1.5 system-ui;background:#e9eef3;margin:0;display:grid;place-items:center;min-height:100vh"><main style="background:#fff;padding:28px;max-width:26rem;margin:16px;border-radius:6px"><h1 style="font-size:1.4rem;margin-top:0">${title}</h1>${body}</main>`,
  { status, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });

export async function proxy(request: NextRequest) {
  if (!keys.length) return NextResponse.next();
  // Cloudflare marks everything it passes on, so a request counts as local only without its marks.
  if (LOCAL.includes(request.headers.get("host") ?? "") && !request.headers.has("cf-ray") && !request.headers.has("cf-connecting-ip")) return NextResponse.next();
  const { pathname } = request.nextUrl;
  // A phone that scans the code for photos has no private link. This page holds nothing, and its two requests need the key from the code.
  if (pathname === "/photo" || pathname === "/icon.svg" || pathname === "/api/photo" || pathname.startsWith("/_next/static/")) return NextResponse.next();
  if (pathname === "/invite") {
    if (request.method === "POST") {
      const key = (await request.text()).slice(0, 200);
      if (!known(key)) return new NextResponse(null, { status: 403 });
      const res = new NextResponse(null, { status: 204 });
      res.cookies.set(COOKIE, key, { httpOnly: true, secure: true, sameSite: "lax", path: "/", maxAge: 7 * 86400 });
      return res;
    }
    // The part after # is never sent to a server by itself, so the key stays out of logs and link previews.
    return page(200, "Opening GP-AI", `<p id="t">One moment.</p><noscript>Please allow JavaScript.</noscript><script>
fetch("/invite",{method:"POST",body:location.hash.slice(1)}).then(function(r){if(r.ok)location.replace("/");else document.getElementById("t").textContent="This link is no longer valid. Links change each time GP-AI is started. Ask the person who sent it for a new one."}).catch(function(){document.getElementById("t").textContent="GP-AI could not be reached. Check your internet connection and open the link again."})</script>`);
  }
  if (known(request.cookies.get(COOKIE)?.value)) return NextResponse.next();
  if (pathname.startsWith("/api/")) return NextResponse.json({ detail: "Open the private link you were sent again. If it does not work, ask for a new one." }, { status: 403 });
  return page(403, "Please use your private link", "<p>GP-AI opens only with the full link that was sent to you. If you just used it, allow cookies for this site and open the link again.</p>");
}
