// 选项按发布页的展示顺序排列。南、北、东校园均属广州校区。
export const campuses = new Map([
  ["南校园", "广州市海珠区"],
  ["北校园", "广州市越秀区"],
  ["东校园", "广州市番禺区 · 大学城"],
  ["深圳校区", "深圳市光明区"],
  ["珠海校区", "珠海市香洲区 · 唐家湾"],
]);

// 实时接口以独立字段为准。模拟商品和旧版接口仍可读出描述末尾的校区。
const prefix = "交易校区：";
export function readCampus(text, storedCampus) {
  const description = String(text ?? "").replace(/\r\n/g, "\n").trimEnd();
  if (storedCampus !== undefined)
    return { campus: campuses.has(storedCampus) ? storedCampus : "", description };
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
