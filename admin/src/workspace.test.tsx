import { afterEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { Button, Modal, Badge } from "./ui";
import { DataTable } from "./table";
import { Login } from "./workspace";
import { day, money, nextMoves, api } from "./api";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
describe("workspace controls", () => {
  it("renders accessible dialogs and actions", () => {
    const close = vi.fn();
    render(
      <Modal
        open
        onOpenChange={close}
        title="Edit dish"
        description="Dish details"
      >
        <Button>Save</Button>
      </Modal>,
    );
    expect(
      screen.getByRole("dialog", { name: "Edit dish" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(close).toHaveBeenCalledWith(false);
  });
  it("sorts a table and opens the selected row", () => {
    const open = vi.fn();
    render(
      <DataTable
        rows={[{ name: "Zinger" }, { name: "Biryani" }]}
        columns={[{ key: "name", title: "Dish" }]}
        onRow={open}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Dish" }));
    expect(screen.getAllByRole("row")[1]).toHaveTextContent("Biryani");
    fireEvent.click(screen.getAllByRole("row")[1]);
    expect(open).toHaveBeenCalledWith({ name: "Biryani" });
  });
  it("signs in with the CSRF header", async () => {
    const user = {
      id: 1,
      name: "Owner",
      email: "owner@example.invalid",
      role: "owner",
      branch_id: null,
      must_change_password: false,
    };
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify(user), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    const login = vi.fn();
    render(<Login onLogin={login} />);
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: user.email },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "test-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(login).toHaveBeenCalledWith(user));
    expect(
      new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-Requested-With"),
    ).toBe("XMLHttpRequest");
  });
  it("formats amounts and limits order transitions", () => {
    expect(money(1829)).toBe("Rs 1,829");
    expect(day()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(nextMoves({ status: "ready", order_type: "dine_in" })).toEqual([
      "served",
    ]);
    expect(nextMoves({ status: "completed", order_type: "delivery" })).toEqual(
      [],
    );
  });
  it("shows API errors without exposing credentials", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "Insufficient permissions." }), {
        status: 403,
      }),
    );
    await expect(api("/admin/panel/menu")).rejects.toThrow(
      "Insufficient permissions.",
    );
  });
});
