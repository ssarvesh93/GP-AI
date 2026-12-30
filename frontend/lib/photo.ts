export interface Shot { url: string; blob: Blob; width: number; height: number; problem: string }
export const MOST_PAGES = 6; // the AI reads this many pages of one report
const LONG = 2400;

/** What would keep the small print from being read. Empty when nothing was found. It is a check of the picture, not of the text. */
function problemOf(source: HTMLCanvasElement): string {
  const { width: W, height: H } = source;
  const tall = Math.max(H, W > H * 1.6 ? 0 : W); // pixels along an upright page
  const scale = Math.min(1, 1400 / Math.max(W, H)), w = Math.round(W * scale), h = Math.round(H * scale);
  const small = Object.assign(document.createElement("canvas"), { width: w, height: h });
  const ctx = small.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(source, 0, 0, w, h);
  const { data } = ctx.getImageData(0, 0, w, h), grey = new Float32Array(w * h);
  for (let i = 0; i < grey.length; i++) grey[i] = 0.3 * data[i * 4] + 0.59 * data[i * 4 + 1] + 0.11 * data[i * 4 + 2];
  const sorted = grey.filter((_, i) => i % 97 === 0).sort();
  if (sorted[Math.floor(sorted.length * 0.9)] < 85) return "The photo is too dark. Use more light, then take it again.";
  // Print has strong, narrow edges. In each small square, compare the finest detail with the contrast: blur keeps the contrast and loses the detail.
  const T = 40, sharp: number[] = [];
  for (let ty = 1; ty + T < h; ty += T) for (let tx = 1; tx + T < w; tx += T) {
    let sum = 0, square = 0, fine = 0;
    for (let y = ty; y < ty + T; y++) for (let x = tx; x < tx + T; x++) {
      const i = y * w + x, v = grey[i], d = 4 * v - grey[i - 1] - grey[i + 1] - grey[i - w] - grey[i + w];
      sum += v; square += v * v; fine += d * d;
    }
    const n = T * T, contrast = square / n - (sum / n) ** 2;
    if (contrast > 150) sharp.push(fine / n / contrast);
  }
  if (sharp.length < 4) return "No print can be seen in this photo. Hold the camera closer, with the whole page in the picture.";
  sharp.sort((a, b) => a - b);
  if (sharp[Math.floor(sharp.length * 0.6)] < 0.35) return "The print looks blurred. Hold still, wait until the picture is sharp, then take it again.";
  if (tall < 1200) return "This camera shows too little detail for small print. Use a phone if you can, or go closer and take the page in parts.";
  return "";
}

/** One page, at a size that keeps small print. Drawing it again also removes hidden details, such as where the photo was taken. */
export async function shotFrom(source: HTMLVideoElement | Blob): Promise<Shot> {
  const picture = source instanceof Blob ? await createImageBitmap(source, { imageOrientation: "from-image" }) : source;
  const [w, h] = picture instanceof HTMLVideoElement ? [picture.videoWidth, picture.videoHeight] : [picture.width, picture.height];
  if (!w || !h) throw new Error("The camera is not ready yet. Try again in a moment.");
  const scale = Math.min(1, LONG / Math.max(w, h));
  const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(w * scale), height: Math.round(h * scale) });
  canvas.getContext("2d")!.drawImage(picture, 0, 0, canvas.width, canvas.height);
  if (picture instanceof ImageBitmap) picture.close();
  const problem = problemOf(canvas);
  const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", 0.85));
  if (!blob) throw new Error("The photo could not be kept. Try again.");
  return { url: URL.createObjectURL(blob), blob, width: canvas.width, height: canvas.height, problem };
}

/** The pages as one file: a picture for one page, a PDF for more. */
export async function asFile(pages: Shot[]): Promise<File> {
  const now = new Date(), two = (n: number) => String(n).padStart(2, "0");
  const name = `Photo of report ${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}.${two(now.getMinutes())}.${two(now.getSeconds())}`;
  if (pages.length === 1) return new File([pages[0].blob], `${name}.jpg`, { type: "image/jpeg" });
  const text = new TextEncoder(), parts: BlobPart[] = [], at: number[] = [];
  let size = 0;
  const add = (x: string | Uint8Array<ArrayBuffer>) => { const b = typeof x === "string" ? text.encode(x) : x; parts.push(b); size += b.length; };
  const object = (n: number, body: string) => { at[n] = size; add(`${n} 0 obj\n${body}\nendobj\n`); };
  add("%PDF-1.4\n");
  object(1, "<</Type/Catalog/Pages 2 0 R>>");
  object(2, `<</Type/Pages/Count ${pages.length}/Kids[${pages.map((_, i) => `${3 + i * 3} 0 R`).join(" ")}]>>`);
  for (const [i, p] of pages.entries()) {
    const n = 3 + i * 3, k = 842 / Math.max(p.width, p.height), W = (p.width * k).toFixed(1), H = (p.height * k).toFixed(1), draw = `q ${W} 0 0 ${H} 0 0 cm /P Do Q`;
    object(n, `<</Type/Page/Parent 2 0 R/MediaBox[0 0 ${W} ${H}]/Resources<</XObject<</P ${n + 2} 0 R>>>>/Contents ${n + 1} 0 R>>`);
    object(n + 1, `<</Length ${draw.length}>>\nstream\n${draw}\nendstream`);
    const bytes = new Uint8Array(await p.blob.arrayBuffer());
    at[n + 2] = size;
    add(`${n + 2} 0 obj\n<</Type/XObject/Subtype/Image/Width ${p.width}/Height ${p.height}/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode/Length ${bytes.length}>>\nstream\n`);
    add(bytes); add("\nendstream\nendobj\n");
  }
  const start = size, count = 3 + pages.length * 3;
  add(`xref\n0 ${count}\n0000000000 65535 f \n${at.slice(1).map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<</Size ${count}/Root 1 0 R>>\nstartxref\n${start}\n%%EOF`);
  return new File(parts, `${name}.pdf`, { type: "application/pdf" });
}
