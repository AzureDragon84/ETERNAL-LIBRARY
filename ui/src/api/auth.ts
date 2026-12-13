import type { paths } from "./schema";

export type LoginResponse =
  paths["/api/auth/login"]["post"]["responses"][200]["content"]["application/json"];

export type AuthUser = LoginResponse["user"];
