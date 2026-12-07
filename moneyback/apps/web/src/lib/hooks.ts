"use client";

import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./api/client";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: async () => unwrap(await api.GET("/v1/me")) });
}
