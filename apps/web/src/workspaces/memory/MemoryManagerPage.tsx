import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { api } from "../../lib/api";
import { useVasStore } from "../../stores/useVasStore";
import { EmptyState, StatusPill, SurfacePanel } from "../../components/ui/Primitives";

const CATEGORIES = ["all", "preference", "goal", "fact", "progress", "episodic"] as const;

export const MemoryManagerPage: React.FC = () => {
  const queryClient = useQueryClient();
  const user = useVasStore((s) => s.user);
  const isGuest = Boolean(user?.is_guest || user?.role === "guest");
  const [category, setCategory] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [newType, setNewType] = useState("preference");
  const [newKey, setNewKey] = useState("coding_style");
  const [newContent, setNewContent] = useState("Prefer typed Python 3.11 + strict TypeScript with deterministic tests.");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const { data: memories = [] } = useQuery({
    queryKey: ["personal", "memories", user?.id, search],
    queryFn: () =>
      api.get<Array<Record<string, unknown>>>(
        `/api/v1/personal/memories${search.trim() ? `?q=${encodeURIComponent(search.trim())}` : ""}`
      ),
    enabled: Boolean(user && !isGuest),
  });

  if (isGuest) {
    return (
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="border-b border-[#27292E] pb-4">
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Memory</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Private persistent memory is disabled in temporary guest demonstration sessions.
          </p>
        </div>
        <SurfacePanel title="Guest Sandbox Restriction">
          <div className="flex flex-wrap items-center justify-between gap-4 text-xs text-[#A0A4AD]">
            <p>
              To protect user privacy and keep guest sessions strictly isolated, personal memory storage requires a registered account.
            </p>
            <Link
              to="/register"
              className="rounded-md bg-[#F0F1F3] px-3.5 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
            >
              Create account
            </Link>
          </div>
        </SurfacePanel>
      </div>
    );
  }

  const filtered = memories.filter((m) => category === "all" || m.memory_type === category);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["personal", "memories"] });

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="border-b border-[#27292E] pb-4">
        <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Memory</h1>
        <p className="mt-1 text-xs text-[#696E78]">
          User-scoped preferences, goals, and facts. Suspected credentials and untrusted instructions are automatically rejected.
        </p>
      </div>

      <SurfacePanel title="Store Confirmed Memory">
        <div className="grid gap-2.5 sm:grid-cols-[130px_150px_1fr_auto]">
          <select
            value={newType}
            onChange={(e) => setNewType(e.target.value)}
            className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-2 text-xs text-[#F0F1F3]"
          >
            {CATEGORIES.filter((c) => c !== "all").map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            value={newKey}
            onChange={(e) => setNewKey(e.target.value)}
            placeholder="Key"
            className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 font-mono text-xs text-[#F0F1F3]"
          />
          <input
            value={newContent}
            onChange={(e) => setNewContent(e.target.value)}
            placeholder="Confirmed preference, goal, or fact..."
            className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]"
          />
          <button
            type="button"
            onClick={async () => {
              setNotice(null);
              try {
                await api.post("/api/v1/personal/memories", {
                  memory_type: newType,
                  key: newKey,
                  content: newContent,
                  user_confirmed: true,
                  consent_granted: true,
                });
                setNotice("Memory saved with user-confirmed provenance.");
                refresh();
              } catch (e) {
                setNotice(e instanceof Error ? e.message : "Failed to save memory");
              }
            }}
            className="rounded-md bg-[#F0F1F3] px-3.5 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
          >
            Store
          </button>
        </div>
        {notice && <p className="mt-2.5 text-xs text-[#70C69B]">{notice}</p>}
      </SurfacePanel>

      <SurfacePanel
        title={`Stored Entries (${filtered.length})`}
        noPadding
        action={
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#696E78]" />
            <input
              aria-label="Search memories"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search key or content..."
              className="w-52 rounded-md border border-[#27292E] bg-[#0B0C0E] py-1.5 pl-8 pr-2.5 text-xs text-[#F0F1F3] placeholder:text-[#696E78]"
            />
          </div>
        }
      >
        <div className="flex flex-wrap gap-1.5 border-b border-[#27292E] px-5 py-2.5">
          {CATEGORIES.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setCategory(c)}
              className={`rounded-md px-2.5 py-1 text-xs capitalize transition-colors ${
                category === c
                  ? "bg-[#202126] text-[#F0F1F3]"
                  : "text-[#696E78] hover:text-[#A0A4AD]"
              }`}
            >
              {c}
            </button>
          ))}
        </div>

        {filtered.length === 0 ? (
          <div className="p-5">
            <EmptyState title="No memories in this category" description="Add a confirmed preference or goal above to personalize planning." />
          </div>
        ) : (
          <div className="divide-y divide-[#27292E] text-xs">
            {filtered.map((m) => (
              <div key={String(m.id)} className="px-5 py-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="font-mono font-medium text-[#F0F1F3]">{String(m.key)}</span>
                    <StatusPill value={String(m.memory_type)} />
                    <span className="font-mono text-[10px] text-[#696E78]">{String(m.source)}</span>
                  </div>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(String(m.id));
                        setEditText(String(m.content));
                      }}
                      className="rounded border border-[#27292E] px-2 py-0.5 text-[11px] text-[#A0A4AD] hover:border-[#373A40] hover:text-[#F0F1F3]"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.delete(`/api/v1/personal/memories/${m.id}`);
                        refresh();
                      }}
                      className="rounded border border-[#E27D83]/30 px-2 py-0.5 text-[11px] text-[#E27D83] hover:bg-[#E27D83]/10"
                    >
                      Delete
                    </button>
                  </div>
                </div>

                {editingId === String(m.id) ? (
                  <div className="mt-2.5 flex gap-2">
                    <input
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
                      className="flex-1 rounded-md border border-[#373A40] bg-[#0B0C0E] px-2.5 py-1.5 text-xs text-[#F0F1F3]"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        await api.put(`/api/v1/personal/memories/${m.id}`, { content: editText, user_confirmed: true });
                        setEditingId(null);
                        refresh();
                      }}
                      className="rounded-md bg-[#F0F1F3] px-3 py-1 text-xs font-medium text-[#0B0C0E]"
                    >
                      Save
                    </button>
                  </div>
                ) : (
                  <p className="mt-1.5 text-[#A0A4AD]">{String(m.content)}</p>
                )}
              </div>
            ))}
          </div>
        )}
      </SurfacePanel>
    </div>
  );
};

export default MemoryManagerPage;
