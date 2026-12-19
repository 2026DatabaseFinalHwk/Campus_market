// 浏览器本地处理原始照片，不保存原文件名、拍摄地点或原始文件。
export const maxPictures = 9;
export const maxFileMB = 20;
const maxSide = 1600;

async function checkFile(file) {
  if (!file.size) throw Error("文件为空，请重新选择");
  if (file.size > maxFileMB * 1024 * 1024) throw Error(`图片超过 ${maxFileMB} MB`);

  // accept 只是选择器提示。先检查文件头，随后让浏览器实际解码。
  const bytes = new Uint8Array(await file.slice(0, 32).arrayBuffer());
  const header = String.fromCharCode(...bytes);
  const jpeg = header.startsWith("\xff\xd8\xff");
  const png = header.startsWith("\x89PNG\r\n\x1a\n");
  const webp = header.startsWith("RIFF") && header.slice(8, 12) === "WEBP";
  const modern = /^ftyp(heic|heix|hevc|hevx|mif1|msf1|avif|avis)/.test(header.slice(4));
  if (!jpeg && !png && !webp && !modern)
    throw Error("格式不支持，请选择 JPG、PNG 或 WebP 图片");
}

function jpegBlob(canvas) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => blob?.size ? resolve(blob) : reject(Error("图片处理失败，请试试较小的照片")),
      "image/jpeg",
      0.85,
    );
  });
}

export async function preparePhoto(file) {
  await checkFile(file);
  const url = URL.createObjectURL(file);
  const source = new Image();
  const canvas = document.createElement("canvas");
  try {
    // 先读取尺寸，再请求完整解码，避免主动展开超大照片的像素缓冲区。
    const unreadable = "浏览器无法读取照片，请换用 JPG 或 PNG";
    source.decoding = "async";
    await new Promise((resolve, reject) => {
      source.onload = resolve;
      source.onerror = () => reject(Error(unreadable));
      source.src = url;
    });
    const { naturalWidth: width, naturalHeight: height } = source;
    if (!width || !height || width * height > 64000000)
      throw Error("图片分辨率异常，请试试较小的照片");
    await source.decode().catch(() => {
      throw Error(unreadable);
    });
    const scale = Math.min(1, maxSide / Math.max(width, height));
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext("2d");
    if (!context) throw Error("浏览器暂时无法处理图片");
    context.fillStyle = "white";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    return await jpegBlob(canvas);
  } finally {
    URL.revokeObjectURL(url);
    canvas.width = canvas.height = 0;
  }
}
