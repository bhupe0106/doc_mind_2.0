import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MarkdownText } from "@/components/markdown-text";

describe("MarkdownText", () => {
  it("renders headings, bold text and bullet lists", () => {
    render(
      <MarkdownText content={"## Overview\n\nThis is **important**.\n\n- one\n- two"} />,
    );
    expect(screen.getByText("Overview")).toBeInTheDocument();
    expect(screen.getByText("important").tagName).toBe("STRONG");
    expect(screen.getByText("one").tagName).toBe("LI");
    expect(screen.getByText("two").tagName).toBe("LI");
  });

  it("renders a markdown table with headers and rows", () => {
    const md = ["| Aspect | A | B |", "| --- | --- | --- |", "| Price | $1 | $2 |"].join("\n");
    render(<MarkdownText content={md} />);
    const table = screen.getByRole("table");
    expect(table).toBeInTheDocument();
    expect(screen.getByText("Aspect")).toBeInTheDocument();
    expect(screen.getByText("Price")).toBeInTheDocument();
    expect(screen.getByText("$2")).toBeInTheDocument();
  });

  it("renders italic emphasis", () => {
    render(<MarkdownText content={"_Extractive answer_"} />);
    expect(screen.getByText("Extractive answer").tagName).toBe("EM");
  });

  it("does not leak raw table separators", () => {
    const md = ["| H |", "| --- |", "| v |"].join("\n");
    const { container } = render(<MarkdownText content={md} />);
    expect(container.textContent).not.toContain("| --- |");
  });
});
