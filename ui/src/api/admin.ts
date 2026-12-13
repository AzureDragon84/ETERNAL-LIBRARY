import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";

export type ConfigSection = components["schemas"]["ConfigSection"];
export type ConfigProperty = components["schemas"]["ConfigProperty"];
export type ConfigUpdateRequest = components["schemas"]["ConfigUpdateRequest"];

export const adminConfigKeys = {
  all: ["admin", "configs"] as const,
};

export function useAdminConfigs() {
  return useQuery<ConfigSection[]>({
    queryKey: adminConfigKeys.all,
    queryFn: () => apiFetch<ConfigSection[]>("/admin/configs"),
    staleTime: 15_000,
  });
}

export function useUpdateAdminConfigs() {
  const client = useQueryClient();
  return useMutation<void, Error, ConfigUpdateRequest[]>({
    mutationFn: (changes) =>
      apiFetch<void>("/admin/configs", {
        method: "PATCH",
        json: changes,
      }),
    onSuccess: (_data, changes) => {
      client.setQueryData<ConfigSection[]>(adminConfigKeys.all, (current) =>
        current?.map((section) => {
          const sectionChanges = changes.filter(
            (change) => change.section === section.key,
          );
          if (sectionChanges.length === 0) return section;
          return {
            ...section,
            properties: section.properties.map((property) => {
              const change = sectionChanges.find((item) => item.key === property.key);
              if (!change || property.sensitive) return property;
              return { ...property, value: change.value };
            }),
          };
        }),
      );
      void client.invalidateQueries({ queryKey: adminConfigKeys.all });
    },
  });
}
