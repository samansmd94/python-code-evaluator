import { afterEach, expect, it, vi } from "vitest";
import { getExercises, getUnifiedDashboard } from "./client";

afterEach(() => vi.unstubAllGlobals());

it("shares concurrent reads and fetches again after completion", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true, json: async () => [],
  });
  vi.stubGlobal("fetch", fetchMock);
  const first = getExercises();
  const second = getExercises();
  expect(first).toBe(second);
  await Promise.all([first, second]);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await getExercises();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("releases failed reads and keeps dashboard filters separate", async () => {
  const fetchMock = vi.fn().mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue({ ok: true, json: async () => ({}) });
  vi.stubGlobal("fetch", fetchMock);
  await expect(getUnifiedDashboard("7d", "all")).rejects.toThrow("Could not reach");
  await Promise.all([getUnifiedDashboard("7d", "all"), getUnifiedDashboard("7d", "custom")]);
  expect(fetchMock).toHaveBeenCalledTimes(3);
});
