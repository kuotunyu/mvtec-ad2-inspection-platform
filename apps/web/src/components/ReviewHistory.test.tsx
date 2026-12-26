import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ReviewHistory } from "./ReviewHistory";

describe("ReviewHistory", () => {
  it("describes empty history as local to this page", () => {
    render(<ReviewHistory entries={[]} />);
    expect(screen.getByText("本頁尚未儲存人工處置。")).toBeVisible();
  });

  it("labels entries as human decisions", () => {
    render(<ReviewHistory entries={[{ imageId: "image-7", filename: "crack.png", revision: 2, decision: "UNCERTAIN", createdAt: "2026-08-09T01:00:00Z" }]} />);
    expect(screen.getByText("crack.png")).toBeVisible();
    expect(screen.getByText("Item image-7")).toBeVisible();
    expect(screen.getByText("Human：不確定")).toBeVisible();
    expect(screen.getByText("Revision 2")).toBeVisible();
  });
});
