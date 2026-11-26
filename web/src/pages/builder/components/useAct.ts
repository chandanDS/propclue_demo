// Run a change, show a toast, and refresh the queries it touches.
import { useCallback, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "../../../ui/kit";

export function useAct(keys: string[][]) {
  const client = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(async <T,>(id: string, fn: () => Promise<T>, done?: string | ((r: T) => string)): Promise<T | undefined> => {
    setBusy(id);
    try {
      const result = await fn();
      if (done) toast(typeof done === "function" ? done(result) : done);
      await Promise.all(keys.map((k) => client.invalidateQueries({ queryKey: k })));
      client.invalidateQueries({ queryKey: ["notifications"] });
      return result;
    } catch (e) {
      toast((e as Error).message, "bad");
      return undefined;
    } finally {
      setBusy(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, toast, JSON.stringify(keys)]);
  return { run, busy };
}
