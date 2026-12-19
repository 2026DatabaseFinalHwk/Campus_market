// 选项按发布页的展示顺序排列。南、北、东校园均属广州校区。
export const campuses = new Map([
  ["南校园", "广州市海珠区"],
  ["北校园", "广州市越秀区"],
  ["东校园", "广州市番禺区 · 大学城"],
  ["深圳校区", "深圳市光明区"],
  ["珠海校区", "珠海市香洲区 · 唐家湾"],
]);

// 兼容现有商品接口。只识别独立成段、完整匹配的末行，不猜测卖家正文里的地点。
const prefix = "交易校区：";
export function readCampus(text) {
  const description = String(text ?? "").replace(/\r\n/g, "\n").trimEnd();
  const split = description.lastIndexOf("\n\n" + prefix);
  if (split !== -1) {
    const campus = description.slice(split + 2 + prefix.length);
    if (campuses.has(campus)) return { campus, description: description.slice(0, split) };
  }
  return { campus: "", description };
}

export function withCampus(text, campus) {
  if (!campuses.has(campus)) throw Error("请选择交易校区");
  const { description } = readCampus(text.trim());
  if (!description.trim()) throw Error("请填写商品描述");
  return description.trim() + "\n\n" + prefix + campus;
}
