import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "../test/render";

const item = { id: "image-1", filename: "part-01.png", source_url: "/source.png", anomaly_map_url: "/map.png", overlay_url: "/overlay.png", anomaly_score: 0.82, threshold: 0.54, model_outcome: "REVIEW", human_decision: null, revision: 0, error: null };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("ReviewQueue", () => {
  it("labels saved decisions by image even when two images both have revision 1", async () => {
    const images = [item, { ...item, id: "image-2", filename: "part-02.png" }, { ...item, id: "image-3", filename: "part-03.png" }];
    const posts: string[] = [];
    const errors = vi.spyOn(console, "error");
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      if (init.method === "POST") {
        const id = String(input).split("/").pop()!;
        posts.push(id);
        return Response.json({
          image_id: id, decision: JSON.parse(String(init.body)).decision,
          revision: 1, created_at: "2026-08-09T01:00:00Z", note: null,
        });
      }
      return Response.json({ items: images.slice(posts.length), total: images.length - posts.length });
    }));
    const user = userEvent.setup();
    renderApp("/review");
    await screen.findByRole("heading", { name: item.filename });
    for (const [choice, next] of [["拒絕", images[1]], ["接受", images[2]]] as const) {
      await user.click(screen.getByRole("button", { name: choice }));
      await user.click(screen.getByRole("button", { name: `確認${choice}` }));
      await screen.findByRole("heading", { name: next.filename });
    }
    expect(posts).toEqual(["image-1", "image-2"]);
    const workspace = screen.getByRole("region", { name: "人工覆核工作區" });
    expect(within(workspace).getByText("Human：待處置")).toBeVisible();
    const history = screen.getByRole("region", { name: "本頁已儲存的人工處置" });
    const rows = within(history).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("part-01.png");
    expect(rows[0]).toHaveTextContent("Human：拒絕");
    expect(rows[1]).toHaveTextContent("part-02.png");
    expect(rows[1]).toHaveTextContent("Human：接受");
    expect(within(history).getAllByText("Revision 1")).toHaveLength(2);
    expect(history).not.toHaveTextContent("part-03.png");
    expect(errors.mock.calls.some(([message]) => String(message).includes("same key"))).toBe(false);
  });

  it("does not submit a keyboard decision before confirmation", async () => {
    const requests: RequestInit[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_input: RequestInfo | URL, init: RequestInit = {}) => { requests.push(init); return new Response(JSON.stringify({ items: [item], total: 1 }), { headers: { "content-type": "application/json" } }); }));
    const user = userEvent.setup();
    renderApp("/review");
    const workspace = await screen.findByRole("region", { name: "人工覆核工作區" });
    workspace.focus();
    await user.keyboard("r");
    expect(screen.getByRole("dialog", { name: "確認人工拒絕" })).toBeVisible();
    expect(requests.filter((request) => request.method === "POST")).toHaveLength(0);
  });

  it("retains the item and explains a revision conflict", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_input: RequestInfo | URL, init: RequestInit = {}) => init.method === "POST" ? new Response(JSON.stringify({ code: "review_revision_conflict", message: "This item was reviewed elsewhere", request_id: "req-1" }), { status: 409, headers: { "content-type": "application/json" } }) : new Response(JSON.stringify({ items: [item], total: 1 }), { headers: { "content-type": "application/json" } })));
    const user = userEvent.setup();
    renderApp("/review");
    await user.click(await screen.findByRole("button", { name: "不確定" }));
    await user.click(screen.getByRole("button", { name: "確認不確定" }));
    expect(await screen.findByText("此項目已由其他操作員完成覆核")).toBeVisible();
  });

  it("does not carry a note over to the next item after a conflict", async () => {
    const next = { ...item, id: "image-2", filename: "part-02.png" };
    const posts: { url: string; body: { note: string | null } }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      if (init.method === "POST") {
        posts.push({ url: String(input), body: JSON.parse(String(init.body)) });
        return new Response(JSON.stringify({ code: "review_revision_conflict", message: "This item was reviewed elsewhere", request_id: "req-1" }), { status: 409, headers: { "content-type": "application/json" } });
      }
      return new Response(JSON.stringify({ items: [posts.length ? next : item], total: 1 }), { headers: { "content-type": "application/json" } });
    }));
    const user = userEvent.setup();
    renderApp("/review");
    await user.type(await screen.findByRole("textbox"), "左上有裂痕");
    await user.click(screen.getByRole("button", { name: "不確定" }));
    await user.click(screen.getByRole("button", { name: "確認不確定" }));
    await screen.findAllByText(/part-02\.png/);
    expect(screen.getByRole("textbox")).toHaveValue("");
    await user.click(screen.getByRole("button", { name: "接受" }));
    await user.click(screen.getByRole("button", { name: "確認接受" }));
    await vi.waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[0].body.note).toBe("左上有裂痕");
    expect(posts[1].url).toContain("image-2");
    expect(posts[1].body.note).toBeNull();
  });

  it("traps focus, supports Escape, and restores the decision trigger", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ items: [item], total: 1 }), { headers: { "content-type": "application/json" } })));
    const user = userEvent.setup();
    renderApp("/review");
    const reject = await screen.findByRole("button", { name: "拒絕" });
    await user.click(reject);
    const cancel = screen.getByRole("button", { name: "取消" });
    const confirm = screen.getByRole("button", { name: "確認拒絕" });
    expect(cancel).toHaveFocus();
    await user.tab({ shift: true });
    expect(confirm).toHaveFocus();
    await user.tab();
    expect(cancel).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(reject).toHaveFocus();
  });
});
