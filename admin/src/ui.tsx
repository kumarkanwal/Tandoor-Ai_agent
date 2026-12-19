import * as Dialog from "@radix-ui/react-dialog";
import * as Dropdown from "@radix-ui/react-dropdown-menu";
import { X, ChevronDown, Inbox, LoaderCircle } from "lucide-react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, panel, send, type Row } from "./api";
import type { ReactNode, ButtonHTMLAttributes } from "react";

export function Button({
  children,
  variant = "default",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "outline" | "ghost" | "danger";
}) {
  return (
    <button {...props} className={"btn btn-" + variant + " " + className}>
      {children}
    </button>
  );
}
export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  drawer = false,
}: {
  open: boolean;
  onOpenChange: (b: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  drawer?: boolean;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className={drawer ? "dialog drawer" : "dialog"}>
          <div className="dialog-head">
            <div>
              <Dialog.Title className="dialog-title">{title}</Dialog.Title>
              <Dialog.Description className="muted">
                {description ?? " "}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" aria-label="Close">
                <X size={18} />
              </Button>
            </Dialog.Close>
          </div>
          <div className="dialog-body">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function Menu({
  trigger,
  items,
}: {
  trigger: ReactNode;
  items: { label: string; onClick: () => void }[];
}) {
  return (
    <Dropdown.Root>
      <Dropdown.Trigger asChild>
        <button className="menu-trigger">
          {trigger}
          <ChevronDown size={14} />
        </button>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content className="dropdown" align="end" sideOffset={6}>
          {items.map((i) => (
            <Dropdown.Item
              key={i.label}
              className="dropdown-item"
              onSelect={i.onClick}
            >
              {i.label}
            </Dropdown.Item>
          ))}
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}
export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: string;
}) {
  return <span className={"badge badge-" + tone}>{children}</span>;
}
export function Empty({
  title = "Nothing here yet",
  text = "Try changing your filters.",
  action,
}: {
  title?: string;
  text?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Inbox size={22} />
      </span>
      <strong>{title}</strong>
      <p>{text}</p>
      {action}
    </div>
  );
}
export function Loading() {
  return (
    <div className="skeletons" aria-label="Loading">
      <div />
      <div />
      <div />
    </div>
  );
}
export function ErrorBox({ error }: { error: unknown }) {
  return (
    <div className="error-box">
      {error instanceof Error ? error.message : "Something went wrong"}
    </div>
  );
}
export function PageHead({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div>
        <div className="eyebrow">URBAN TANDOOR WORKSPACE</div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <div className="head-actions">{actions}</div>
    </div>
  );
}
export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={"panel " + className}>
      {title && (
        <div className="panel-head">
          <div>
            <h2>{title}</h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}
export function useData<T = Row>(
  path: string,
  enabled = true,
  interval?: number,
) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api<T>(panel(path)),
    enabled,
    refetchInterval: interval,
  });
}
export function useAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      path,
      method,
      data,
    }: {
      path: string;
      method: string;
      data?: unknown;
    }) => send(panel(path), method, data),
    onSuccess: () => {
      void qc.invalidateQueries();
      toast.success("Changes saved");
    },
    onError: (e: Error) => toast.error(e.message),
  });
}
export function BusyButton({
  busy,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { busy: boolean }) {
  return (
    <Button {...props} disabled={busy || props.disabled}>
      {busy && <LoaderCircle size={16} className="spin" />}
      {children}
    </Button>
  );
}
