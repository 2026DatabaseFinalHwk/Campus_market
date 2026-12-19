import { orderStatusLabel } from "./trade-utils.js";

// 超时由服务器判断，避免设备时间误差导致收货按钮提前失效。
export function progressLabel(order) {
  if (order.dispute?.status === "open") return "争议处理中";
  if (order.status === "pending" && order.delivered_at) {
    return order.expiry_due ? "确认超时，等待介入" : "已申报交付，待确认";
  }
  if (order.expiry_due) return "已超时，等待退款";
  if (order.timed_out) return "超时已取消";
  return orderStatusLabel(order.status);
}
