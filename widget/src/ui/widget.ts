import {
  ApiClient,
  ApiError,
  type CartLine,
  type Dish,
  type Greeting,
} from "../api";
import type { WidgetConfig } from "../config";
import { element, renderText } from "../render";
import { SessionManager } from "../session";
import { initialState, restoreOrder, type DisplayMessage } from "../state";
import { cartPanel, dishCards, orderCard, reviewReceipt } from "./cards";

const ICON = "🔥";
export class Widget {
  private api: ApiClient;
  private sessions: SessionManager;
  private state = initialState();
  private panel = element("section", "panel");
  private recentlyAdded = new Set<string>();
  private launcher = element("button", "launcher", "🔥");
  private launcherWrap = element("div", "launcher-wrap");
  private dot = element("span", "unread");
  private tooltip = element("span", "launcher-tooltip", "Order here");
  private list = element("div", "messages");
  private notice = element("button", "notice");
  private input = element("textarea", "input");
  private sendButton = element("button", "send", "➤");
  private counter = element("span", "counter");
  private branchChip = element("div", "branch-chip");
  private cartArea = element("div", "cart-area");
  private cartExpanded = false;
  private cartToast: string | null = null;
  private cartToastTimer: ReturnType<typeof setTimeout> | null = null;
  private branchName: string | null = null;
  private undoAction: (() => Promise<void>) | null = null;
  private undoTimer: ReturnType<typeof setTimeout> | null = null;
  private restoring: Promise<void>;
  private retryText: string | null = null;
  private retryAction: string | undefined;
  private retryId: string | undefined;
  private thinking = false;
  private isOpen = false;
  private followMessages = true;
  private renderingMessages = false;
  private userScrolling = false;
  private scrollTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private root: ShadowRoot,
    private config: WidgetConfig,
  ) {
    this.api = new ApiClient(config.apiBase);
    this.sessions = new SessionManager(this.api);
    this.build();
    this.restoring = this.restore();
    if (config.open || config.mode === "centered") void this.open();
  }

  private build(): void {
    const shell = element("div", `shell ${this.config.position} ${this.config.mode ?? "floating"}`);
    this.launcher.type = "button";
    this.launcher.setAttribute("aria-label", "Open chat");
    this.launcher.append(this.dot);
    this.launcher.addEventListener("click", () => void this.toggle());
    try {
      this.tooltip.hidden = localStorage.getItem("utg_seen_launcher") === "1";
    } catch {
      /* storage is optional */
    }
    this.launcherWrap.append(this.tooltip, this.launcher);
    this.tooltip.textContent = "Order karein 🍽️";
    setTimeout(() => { this.tooltip.hidden = true; }, 10000);
    this.panel.hidden = true;
    this.panel.setAttribute("aria-label", "Restaurant chat");
    const header = element("header", "header");
    const avatar = element("span", "header-avatar", ICON);
    avatar.setAttribute("aria-hidden", "true");
    const heading = element("div", "heading");
    heading.append(
      element("strong", "title", this.config.title),
      element("span", "subtitle", this.config.subtitle),
      this.branchChip,
    );
    this.branchChip.hidden = true;
    const newChat = element("button", "header-button", "↻");
    newChat.type = "button";
    newChat.setAttribute("aria-label", "Start a new chat");
    newChat.addEventListener("click", () => void this.reset());
    const close = element("button", "header-button close", "×");
    close.type = "button";
    close.hidden = this.config.mode === "centered";
    close.setAttribute("aria-label", "Close chat");
    close.addEventListener("click", () => this.close());
    header.append(avatar, heading, newChat, close);
    this.list.setAttribute("role", "log");
    this.list.setAttribute("aria-live", "polite");
    const markUserScroll = () => {
      this.userScrolling = true;
      if (this.scrollTimer) clearTimeout(this.scrollTimer);
      this.scrollTimer = setTimeout(() => {
        this.userScrolling = false;
      }, 500);
    };
    this.list.addEventListener("wheel", markUserScroll, { passive: true });
    this.list.addEventListener("touchmove", markUserScroll, { passive: true });
    this.list.addEventListener("pointerdown", (event) => {
      if (event.target === this.list) markUserScroll();
    });
    this.list.addEventListener("keydown", (event) => {
      if (
        ["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End"].includes(
          event.key,
        )
      )
        markUserScroll();
    });
    this.list.addEventListener("scroll", () => {
      if (!this.renderingMessages && this.userScrolling)
        this.followMessages =
          this.list.scrollHeight -
            this.list.scrollTop -
            this.list.clientHeight <
          60;
    });
    window.addEventListener("resize", () => {
      if (this.followMessages)
        requestAnimationFrame(() => {
          this.list.scrollTop = this.list.scrollHeight;
        });
    });
    this.notice.type = "button";
    this.notice.hidden = true;
    this.notice.addEventListener("click", () => {
      if (this.undoAction) {
        const undo = this.undoAction;
        this.undoAction = null;
        this.notice.hidden = true;
        void undo();
      } else if (this.retryText) {
        const text = this.retryText;
        const action = this.retryAction;
        const id = this.retryId;
        this.retryText = null;
        void this.send(text, action, id);
      } else {
        this.notice.hidden = true;
        this.restoring = this.restore();
        void this.open();
      }
    });
    const form = element("form", "composer");
    this.input.placeholder = "Type your message…";
    this.input.setAttribute("aria-label", "Message");
    this.input.maxLength = 1000;
    this.input.rows = 1;
    this.input.addEventListener("input", () => this.syncInput());
    this.input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        void this.send();
      }
    });
    this.sendButton.type = "submit";
    this.sendButton.setAttribute("aria-label", "Send message");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      void this.send();
    });
    form.append(this.input, this.counter, this.sendButton);
    this.panel.addEventListener("keydown", (event) => {
      if (event.key === "Escape") this.close();
    });
    this.panel.append(header, this.cartArea, this.list, this.notice, form);
    this.root.addEventListener("click", (event) => {
      if (this.cartExpanded && !event.composedPath().includes(this.cartArea)) {
        this.cartExpanded = false;
        this.renderCart();
      }
    });
    document.addEventListener("click", (event) => {
      if (this.cartExpanded && !event.composedPath().includes(this.root.host)) {
        this.cartExpanded = false;
        this.renderCart();
      }
    });
    shell.append(this.panel, this.launcherWrap);
    this.root.append(shell);
    this.syncInput();
  }

  private async restore(): Promise<void> {
    try {
      const previous = await this.sessions.restore();
      if (previous) {
        this.state.session = previous.state;
        this.state.cart = previous.state.cart;
        this.state.messages = previous.messages.map((message) => ({
          ...message,
          order:
            message.role === "assistant"
              ? restoreOrder(message.content)
              : undefined,
        }));
        this.renderMessages();
        this.renderCart();
        await this.refreshBranch();
        this.renderMessages();
      }
    } catch (error) {
      this.showError(error);
    }
  }
  private async create(): Promise<void> {
    const greeting = await this.sessions.create();
    this.applyGreeting(greeting);
  }
  private applyGreeting(greeting: Greeting): void {
    this.state.messages = [
      {
        role: "assistant",
        content: greeting.greeting,
        created_at: new Date().toISOString(),
        quickReplies: greeting.quick_replies,
      },
    ];
    this.state.session = null;
    this.state.cart = null;
    this.branchName = null;
    this.renderCart();
    this.renderMessages();
    this.renderCart();
  }
  async open(): Promise<void> {
    this.isOpen = true;
    this.panel.hidden = false;
    this.launcherWrap.hidden = true;
    this.dot.classList.remove("show");
    this.tooltip.hidden = true;
    try {
      localStorage.setItem("utg_seen_launcher", "1");
    } catch {
      /* storage is optional */
    }
    this.launcher.setAttribute("aria-label", "Close chat");
    this.input.focus();
    await this.restoring;
    if (!this.sessions.id) {
      try {
        this.setBusy(true);
        await this.create();
      } catch (error) {
        this.showError(error);
      } finally {
        this.setBusy(false);
      }
    }
    if (this.isOpen && !this.input.disabled) this.input.focus();
  }
  close(): void {
    if (this.config.mode === "centered") return;
    this.isOpen = false;
    this.panel.hidden = true;
    this.launcherWrap.hidden = false;
    this.launcher.setAttribute("aria-label", "Open chat");
    this.launcher.focus();
  }
  async toggle(): Promise<void> {
    if (this.isOpen) this.close();
    else await this.open();
  }
  async reset(): Promise<void> {
    if (this.state.busy) return;
    this.sessions.clear();
    this.state = initialState();
    this.branchChip.hidden = true;
    this.notice.hidden = true;
    this.renderMessages();
    try {
      this.setBusy(true);
      await this.create();
    } catch (error) {
      this.showError(error);
    } finally {
      this.setBusy(false);
    }
  }
  private setBusy(value: boolean): void {
    this.state.busy = value;
    this.input.disabled = value;
    this.syncInput();
    this.renderMessages();
    this.renderCart();
  }
  private syncInput(): void {
    const remaining = 1000 - this.input.value.length;
    this.counter.textContent = remaining <= 100 ? String(remaining) : "";
    this.sendButton.disabled = this.state.busy || !this.input.value.trim();
  }
  private showError(error: unknown, retry?: string): void {
    const kind = error instanceof ApiError ? error.kind : "network";
    if (this.undoTimer) {
      clearTimeout(this.undoTimer);
      this.undoTimer = null;
    }
    this.undoAction = null;
    this.retryText = retry ?? null;
    this.notice.textContent =
      kind === "rate"
        ? "You're sending messages too fast. Please wait a moment."
        : kind === "busy"
          ? "Our assistant is busy right now. Please try again shortly."
          : kind === "expired"
            ? "This chat expired. Starting a new one…"
            : kind === "network"
              ? "Connection problem. Tap to retry."
              : "Unable to complete that. Please try again.";
    this.notice.hidden = false;
  }
  async send(value?: string, action?: string, retryId?: string): Promise<void> {
    const text = (value ?? this.input.value).trim();
    if (!text || text.length > 1000 || this.state.busy) return;
    this.notice.hidden = true;
    this.retryText = null;
    this.retryAction = action;
    this.retryId = retryId ?? crypto.randomUUID();
    this.input.value = "";
    let appended = false;
    const historySize = this.state.messages.length;
    this.setBusy(true);
    const thinkingTimer = setTimeout(() => {
      this.thinking = true;
      this.renderMessages();
    }, 6000);
    try {
      if (!this.sessions.id) await this.create();
      this.state.messages.push({
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      });
      appended = true;
      this.renderMessages();
      const turn = await this.api.send(
        this.sessions.id!,
        text,
        action,
        this.retryId,
      );
      this.updateCart(turn.cart);
      this.state.messages.push({
        role: "assistant",
        content: turn.reply,
        receipt: turn.receipt,
        created_at: new Date().toISOString(),
        quickReplies: turn.quick_replies,
        dishes: turn.suggested_items,
        order: turn.order ?? undefined,
      });
      if (!this.isOpen) this.dot.classList.add("show");
      try {
        this.state.session = await this.api.state(this.sessions.id!);
        this.updateCart(this.state.session.cart);
        await this.refreshBranch();
      } catch {
        /* reply already succeeded */
      }
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.kind === "network" &&
        appended &&
        (await this.recoverTurn(text, historySize))
      ) {
        this.input.value = "";
        this.notice.hidden = true;
        return;
      }
      if (appended) this.state.messages.pop();
      this.input.value = text;
      if (error instanceof ApiError && error.kind === "expired") {
        this.sessions.clear();
        this.showError(error);
        try {
          await this.create();
        } catch {
          /* keep draft */
        }
      } else this.showError(error, text);
    } finally {
      clearTimeout(thinkingTimer);
      this.thinking = false;
      this.setBusy(false);
    }
  }
  private async recoverTurn(
    text: string,
    historySize: number,
  ): Promise<boolean> {
    this.notice.textContent = "Connection problem. Checking the last reply…";
    this.notice.hidden = false;
    for (let attempt = 0; attempt < 2; attempt++) {
      if (attempt) await new Promise((resolve) => setTimeout(resolve, 1500));
      try {
        const restored = await this.sessions.restore();
        if (!restored || restored.messages.length < historySize + 2) continue;
        const lastUser = restored.messages[restored.messages.length - 2];
        const lastReply = restored.messages[restored.messages.length - 1];
        if (
          lastUser?.role !== "user" ||
          lastUser.content !== text ||
          lastReply?.role !== "assistant"
        )
          continue;
        const session =
          restoreOrder(lastReply.content) &&
          restored.state.stage !== "ordered" &&
          this.sessions.id
            ? await this.api.state(this.sessions.id)
            : restored.state;
        this.state.session = session;
        this.state.cart = session.cart;
        this.state.messages = restored.messages.map((message) => ({
          ...message,
          order:
            message.role === "assistant"
              ? restoreOrder(message.content)
              : undefined,
        }));
        if (!this.isOpen) this.dot.classList.add("show");
        await this.refreshBranch();
        return true;
      } catch {
        /* preserve the draft if recovery cannot reach the server */
      }
    }
    return false;
  }
  private async refreshBranch(): Promise<void> {
    const state = this.state.session;
    if (!state?.branch_id) {
      this.branchName = null;
      this.branchChip.hidden = true;
      return;
    }
    try {
      const branch = await this.api.branch(state.branch_id);
      this.branchName = branch.name;
      this.branchChip.textContent = `${branch.name} · ${(state.order_type ?? "").replace("_", "-")}`;
      this.branchChip.hidden = false;
    } catch {
      this.branchChip.hidden = true;
    }
  }
  private renderCart(): void {
    this.cartArea.replaceChildren();
    if (!this.state.cart?.lines.length) {
      this.cartExpanded = false;
      return;
    }
    this.cartArea.append(
      cartPanel(
        this.config.apiBase,
        this.state.cart,
        this.cartExpanded,
        this.state.session?.order_type ?? null,
        () => {
          this.cartExpanded = !this.cartExpanded;
          this.renderCart();
        },
        (line, quantity) => {
          void this.changeQuantity(line, quantity);
        },
        this.state.busy,
      ),
    );
    if (this.cartToast) {
      const toast = element("div", "cart-toast", this.cartToast);
      toast.setAttribute("role", "status");
      this.cartArea.append(toast);
      this.cartArea.querySelector(".cart-bar")?.classList.add("cart-pulse");
    }
  }
  private updateCart(cart: typeof this.state.cart): void {
    const old = new Map(this.state.cart?.lines.map((line) => [line.menu_code, line.quantity]) ?? []);
    const added = cart?.lines.filter((line) => line.quantity > (old.get(line.menu_code) ?? 0)) ?? [];
    this.state.cart = cart;
    if (added.length) {
      this.recentlyAdded = new Set(added.map(line=>line.menu_code));
      const line = added[0];
      const quantity = line.quantity - (old.get(line.menu_code) ?? 0);
      this.cartToast = `+${quantity} ${line.name}`;
      if (this.cartToastTimer) clearTimeout(this.cartToastTimer);
      this.cartToastTimer = setTimeout(() => {
        this.cartToast = null;
        this.recentlyAdded.clear();
        this.renderMessages();
        this.renderCart();
      }, 2000);
    }
    this.renderCart();
  }
  private async addDish(dish: Dish): Promise<void> {
    await this.send(`Add 1 ${dish.name}`, `add_item:${dish.menu_code}`);
  }
  private async changeQuantity(
    line: CartLine,
    quantity: number,
  ): Promise<void> {
    if (!this.sessions.id || this.state.busy) return;
    this.notice.hidden = true;
    this.undoAction = null;
    this.setBusy(true);
    try {
      const result =
        quantity === 0
          ? await this.api.remove(this.sessions.id, line.menu_code)
          : await this.api.update(this.sessions.id, line.menu_code, quantity);
      this.updateCart(result.cart);
      if (quantity === 0) {
        const id = this.sessions.id;
        this.undoAction = async () => {
          if (this.sessions.id !== id || this.state.busy) return;
          this.setBusy(true);
          try {
            this.updateCart((await this.api.add(id, line.menu_code)).cart);
          } catch (error) {
            if (error instanceof ApiError && error.kind === "expired")
              await this.restartExpired(error);
            else this.showError(error);
          } finally {
            this.setBusy(false);
          }
        };
        this.notice.textContent = `${line.name} removed. Undo`;
        this.notice.hidden = false;
        if (this.undoTimer) clearTimeout(this.undoTimer);
        this.undoTimer = setTimeout(() => {
          this.undoAction = null;
          this.notice.hidden = true;
        }, 5000);
      }
    } catch (error) {
      if (error instanceof ApiError && error.kind === "expired")
        await this.restartExpired(error);
      else this.showError(error);
    } finally {
      this.setBusy(false);
    }
  }
  private async restartExpired(error: ApiError): Promise<void> {
    this.sessions.clear();
    this.showError(error);
    try {
      await this.create();
    } catch (failure) {
      this.showError(failure);
    }
  }
  private renderMessages(): void {
    const scrollTop = this.list.scrollTop;
    const atBottom = this.followMessages;
    this.renderingMessages = true;
    this.list.replaceChildren();
    this.state.messages.forEach((message, index) =>
      this.list.append(
        this.messageNode(message, index === this.state.messages.length - 1),
      ),
    );
    if (this.state.busy) {
      const typing = element(
        "div",
        "typing",
        this.thinking ? "Thinking about your order…" : "●  ●  ●  typing…",
      );
      typing.setAttribute("role", "status");
      this.list.append(typing);
    }
    this.list.scrollTop = atBottom ? this.list.scrollHeight : scrollTop;
    this.renderingMessages = false;
    if (atBottom)
      requestAnimationFrame(() => {
        if (this.followMessages) this.list.scrollTop = this.list.scrollHeight;
      });
  }
  private messageNode(message: DisplayMessage, latest: boolean): HTMLElement {
    const row = element("div", `message-row ${message.role}`);
    if (message.role === "assistant") {
      const avatar = element("span", "bot-avatar", ICON);
      avatar.setAttribute("aria-hidden", "true");
      row.append(avatar);
    }
    const content = element("div", "message-content");
    const bubble = element("div", "bubble");
    bubble.append(renderText(message.content));
    bubble.title = new Date(message.created_at).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
    if (message.receipt) {
      if (message.content.startsWith("✅")) {
        bubble.replaceChildren(renderText(message.content.split("\n")[0]));
        content.append(bubble);
      }
      content.classList.add("receipt-content");
      content.append(reviewReceipt(message.receipt, message.created_at));
    } else content.append(bubble);
    if (message.dishes?.length)
      content.append(
        dishCards(
          this.config.apiBase,
          message.dishes,
          (dish) => {
            void this.addDish(dish);
          },
          this.state.busy,
          this.recentlyAdded,
        ),
      );
    if (message.order)
      content.append(
        orderCard(
          message.order,
          this.state.session,
          this.branchName,
          (number) => {
            void this.send(`Track order ${number}`, "track_order");
          },
        ),
      );
    if (
      latest &&
      message.role === "assistant" &&
      message.quickReplies?.length
    ) {
      const replies = element("div", "quick-replies");
      for (const reply of message.quickReplies) {
        const label = typeof reply === "string" ? reply : reply.label;
        const action = typeof reply === "string" ? undefined : reply.action;
        const chip = element("button", "chip", label);
        chip.type = "button";
        chip.addEventListener("click", () => void this.send(label, action));
        replies.append(chip);
      }
      content.append(replies);
    }
    row.append(content);
    return row;
  }
}
