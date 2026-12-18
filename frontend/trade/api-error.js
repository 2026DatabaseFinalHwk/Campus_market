/** 统一的前端请求错误，字段与后端约定的 status/code/message 对齐。 */
export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || "请求失败");
    this.name = "ApiError";
    this.status = status;
    this.code = code || "REQUEST_FAILED";
  }
}
