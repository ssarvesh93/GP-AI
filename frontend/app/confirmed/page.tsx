import Link from "next/link";

/** Where Cloudflare returns a doctor who confirmed the email again. The tab with the unfinished work notices it by itself. */
export default function Confirmed() {
  return <main className="entry"><div className="sheet stack"><h1>Your email is confirmed</h1><p>You can close this tab and go back to the one you were working in. It continues by itself.</p><p><Link href="/">Or open GP-AI here</Link></p></div></main>;
}
