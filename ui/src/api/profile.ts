import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";

export type TokenResponse = components["schemas"]["TokenResponse"];

export const profileKeys = {
  referral: ["profile", "referral"] as const,
};

export function useReferralToken(enabled = true) {
  return useQuery<TokenResponse>({
    queryKey: profileKeys.referral,
    queryFn: () => apiFetch<TokenResponse>("/auth/me/create-token", { method: "POST" }),
    enabled,
    staleTime: Infinity,
    retry: false,
  });
}

function refreshMe(client: ReturnType<typeof useQueryClient>) {
  void client.invalidateQueries({ queryKey: ["auth", "me"] });
}

export function useUpdateName() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) =>
      apiFetch<boolean>("/auth/me/name", { method: "PUT", json: { name } }),
    onSuccess: () => refreshMe(client),
  });
}

export function useChangePassword() {
  return useMutation({
    mutationFn: (vars: { old_password: string; new_password: string }) =>
      apiFetch<boolean>("/auth/me/password", { method: "PUT", json: vars }),
  });
}

export function useSendOtp() {
  return useMutation({
    mutationFn: () => apiFetch<TokenResponse>("/auth/me/send-otp", { method: "POST" }),
  });
}

export function useVerifyOtp() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ otp, token }: { otp: string; token: string }) =>
      apiFetch<boolean>("/auth/verify-otp", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ otp, token }),
      }),
    onSuccess: () => refreshMe(client),
  });
}
