// 交易资格由后端判断。试用账号可以参加模拟交易，但不代表已核验学生身份。
export function canTrade(user) {
  return user?.is_verified === true || user?.is_test_account === true;
}

export function accountStatus(user, emailRegistration = user.email_registration, sysuSso = user.sysu_sso) {
  if (user.is_test_account) return "测试账号";
  if ((emailRegistration || sysuSso) && user.role === "admin") return "管理员账号";
  if (sysuSso && user.is_verified && user.verification_method === "sso") return "中大统一认证已通过";
  if (emailRegistration && user.is_verified && user.verification_method === "email") return "校园邮箱已验证";
  return user.is_verified ? "已认证" : "未认证";
}

export function withoutTradeAccess(user) {
  return { ...user, is_verified: false, is_test_account: false };
}
