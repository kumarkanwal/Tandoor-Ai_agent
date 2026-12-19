import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  DndContext,
  DragEndEvent,
  useDraggable,
  useDroppable,
  PointerSensor,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { useSearchParams, useNavigate } from "react-router-dom";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Activity,
  ChefHat,
  Clock3,
  ClipboardList,
  Columns3,
  Table2,
  ReceiptText,
  Printer,
  Volume2,
  Search,
  CheckCircle2,
  ShoppingBag,
  Wallet,
  MessagesSquare,
  TrendingUp,
} from "lucide-react";
import { toast } from "sonner";
import {
  api,
  send,
  panel,
  money,
  label,
  dateTime,
  day,
  nextMoves,
  type Row,
} from "./api";
import {
  Badge,
  Button,
  Modal,
  PageHead,
  Panel,
  Loading,
  ErrorBox,
  Empty,
  useData,
  useAction,
} from "./ui";
import { DataTable } from "./table";
import { RevenueChart, TypeChart, TopChart, Spark } from "./charts";
import type { PageProps } from "./workspace";
const query = (branch: number | null) => (branch ? "branch=" + branch : "");
const reportPath = (start: string, end: string, b: number | null) =>
  "/reports?" +
  new URLSearchParams({
    from: start,
    to: end,
    ...(b ? { branch: String(b) } : {}),
  });
const chartData = (d: Row[]) =>
  d.map((x) => ({ ...x, revenue: Number(x.revenue) }));
export function Status({ value }: { value: string }) {
  const tone =
    value === "cancelled"
      ? "red"
      : value === "placed"
        ? "orange"
        : value === "completed"
          ? "green"
          : value === "ready"
            ? "green"
            : "blue";
  return <Badge tone={tone}>{label(value)}</Badge>;
}
function OrderCell({ o }: { o: Row }) {
  return (
    <div className="cell-stack">
      <strong>{o.order_number ?? o.reference}</strong>
      <small>
        {o.is_demo ? "Demo · " : ""}
        {dateTime(o.placed_at)}
      </small>
    </div>
  );
}
export function Overview({ branch, branchName, user }: PageProps) {
  const week = useData<Row>(reportPath(day(-6), day(), branch));
  const today = useData<Row>(reportPath(day(), day(), branch));
  const yesterday = useData<Row>(reportPath(day(-1), day(-1), branch));
  const orders = useData<Row[]>(
    "/orders?" + query(branch) + "&limit=6",
    true,
    5000,
  );
  const tickets = useData<Row[]>("/tickets?" + query(branch));
  const [range, setRange] = useState(7);
  const monthly = useData<Row>(
    reportPath(day(-29), day(), branch),
    range === 30,
  );
  const series = range === 7 ? week.data : monthly.data;
  const d = today.data,
    prev = yesterday.data;
  const change = (a: number, b: number) =>
    b ? (((a - b) * 100) / b).toFixed(1) : null;
  const metrics = [
    [
      "Revenue today",
      money(d?.revenue),
      TrendingUp,
      change(+d?.revenue || 0, +prev?.revenue || 0),
    ],
    [
      "Orders today",
      d?.orders ?? "—",
      ShoppingBag,
      change(+d?.orders || 0, +prev?.orders || 0),
    ],
    [
      "Average order",
      money(d?.average),
      Wallet,
      change(+d?.average || 0, +prev?.average || 0),
    ],
    [
      "Active chats",
      d?.active_chats ?? "—",
      MessagesSquare,
      change(+d?.active_chats || 0, +d?.previous_active_chats || 0),
    ],
  ] as const;
  const navigate = useNavigate();
  return (
    <>
      <PageHead
        title="Overview"
        subtitle="Your restaurant at a glance."
        actions={
          <Badge tone="orange">
            <Activity size={14} /> Live workspace
          </Badge>
        }
      />
      {today.isLoading ? (
        <Loading />
      ) : today.error ? (
        <ErrorBox error={today.error} />
      ) : (
        <div className="metrics">
          {metrics.map(([name, value, Icon, c], i) => (
            <div className="metric" key={name}>
              <div className="metric-top">
                <span className="metric-icon">
                  <Icon size={19} />
                </span>
                <Spark
                  data={(week.data?.by_day ?? []).map((x: Row) =>
                    Number(
                      x[["revenue", "orders", "average", "active_chats"][i]] ??
                        0,
                    ),
                  )}
                />
              </div>
              <div className="metric-value">{value}</div>
              <div className="metric-label">{name}</div>
              <div className="metric-change">
                {c !== null ? (
                  <>
                    <span className={+c >= 0 ? "positive" : "negative"}>
                      {+c >= 0 ? (
                        <ArrowUpRight size={13} />
                      ) : (
                        <ArrowDownRight size={13} />
                      )}{" "}
                      {Math.abs(+c)}%
                    </span>{" "}
                    vs yesterday
                  </>
                ) : (
                  "Live activity"
                )}
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="dashboard-grid">
        <Panel
          title="Revenue overview"
          subtitle="Daily revenue in PKR"
          actions={
            <div className="segmented">
              {[7, 30].map((n) => (
                <button
                  key={n}
                  className={range === n ? "selected" : ""}
                  onClick={() => setRange(n)}
                >
                  {n} days
                </button>
              ))}
            </div>
          }
        >
          {series ? (
            <RevenueChart data={chartData(series.by_day)} />
          ) : (
            <Loading />
          )}
        </Panel>
        <Panel title="Orders by type" subtitle="Last 7 days">
          {week.isLoading ? (
            <Loading />
          ) : week.error ? (
            <ErrorBox error={week.error} />
          ) : week.data?.by_type?.length ? (
            <TypeChart data={week.data.by_type} />
          ) : (
            <Empty title="No orders yet" text="Order types will appear here." />
          )}
        </Panel>
      </div>
      <div className="dashboard-grid bottom-grid">
        <Panel
          title="Latest orders"
          subtitle="Recent activity across your branches"
          actions={
            <Button variant="ghost" onClick={() => navigate("/orders")}>
              View orders <ArrowRight size={15} />
            </Button>
          }
        >
          {orders.isLoading ? (
            <Loading />
          ) : orders.error ? (
            <ErrorBox error={orders.error} />
          ) : orders.data?.length ? (
            <DataTable
              rows={orders.data}
              onRow={(o) =>
                navigate(
                  "/orders?search=" +
                    encodeURIComponent(o.order_number ?? o.reference),
                )
              }
              columns={[
                {
                  key: "order_number",
                  title: "Order",
                  render: (o) => <OrderCell o={o} />,
                },
                {
                  key: "branch_id",
                  title: "Branch",
                  render: (o) => branchName(o.branch_id),
                },
                {
                  key: "total_pkr",
                  title: "Total",
                  render: (o) => money(o.total_pkr),
                },
                {
                  key: "status",
                  title: "Status",
                  render: (o) => <Status value={o.status} />,
                },
              ]}
            />
          ) : (
            <Empty title="No orders yet" />
          )}
        </Panel>
        <Panel
          title="Open tickets"
          subtitle="Requests that need attention"
          actions={
            <Button variant="ghost" onClick={() => navigate("/tickets")}>
              <ArrowRight size={16} />
            </Button>
          }
        >
          {tickets.isLoading && <Loading />}
          {tickets.error && <ErrorBox error={tickets.error} />}
          {tickets.data
            ?.filter((t) => t.status === "open")
            .slice(0, 4)
            .map((t) => (
              <div className="list-row" key={t.id}>
                <span className="metric-icon">
                  <ClipboardList size={16} />
                </span>
                <div className="cell-stack">
                  <strong>{label(t.type)}</strong>
                  <small>{t.message}</small>
                </div>
                <Badge tone="orange">Open</Badge>
              </div>
            ))}
          {tickets.isSuccess && !tickets.data.some((t) => t.status === "open") && (
            <Empty title="All caught up" text="There are no open tickets." />
          )}
        </Panel>
      </div>
      <Panel title="Top dishes" subtitle="By quantity · last 7 days">
        {week.isLoading ? (
          <Loading />
        ) : week.error ? (
          <ErrorBox error={week.error} />
        ) : week.data?.top_quantity?.length ? (
          <TopChart data={week.data.top_quantity} />
        ) : (
          <Empty title="No dish sales yet" />
        )}
      </Panel>
    </>
  );
}
function age(v: string) {
  const m = Math.max(
    0,
    Math.floor((Date.now() - new Date(v).getTime()) / 60000),
  );
  return { m, tone: m >= 30 ? "red" : m >= 15 ? "orange" : "neutral" };
}
function OrderTile({
  o,
  branchName,
  onOpen,
}: {
  o: Row;
  branchName: (n: number) => string;
  onOpen: () => void;
}) {
  const drag = useDraggable({ id: String(o.id), data: o });
  const a = age(o.placed_at);
  return (
    <article
      ref={drag.setNodeRef}
      {...drag.listeners}
      {...drag.attributes}
      className={"order-tile " + (drag.isDragging ? "dragging" : "")}
      onDoubleClick={onOpen}
    >
      <div className="tile-top">
        <strong>{o.order_number ?? o.reference}</strong>
        <Badge tone={a.tone}>
          <Clock3 size={12} /> {a.m}m
        </Badge>
      </div>
      <div className="tile-badges">
        <Badge>{label(o.order_type ?? o.fulfillment)}</Badge>
        <Badge>{branchName(o.branch_id)}</Badge>
        {o.is_demo && <Badge tone="orange">Demo</Badge>}
      </div>
      <div className="tile-bottom">
        <span>{o.party_size ? o.party_size + " guests" : ""}</span>
        <Button
          variant="ghost"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={onOpen}
        >
          Details <ArrowRight size={14} />
        </Button>
      </div>
    </article>
  );
}
function Column({
  status,
  orders,
  branchName,
  open,
}: {
  status: string;
  orders: Row[];
  branchName: (n: number) => string;
  open: (id: number) => void;
}) {
  const drop = useDroppable({ id: status });
  return (
    <div
      ref={drop.setNodeRef}
      className={"kanban-column " + (drop.isOver ? "over" : "")}
    >
      <div className="column-head">
        <span className={"status-dot dot-" + status} />
        <strong>{label(status)}</strong>
        <span className="count">{orders.length}</span>
      </div>
      {orders.map((o) => (
        <OrderTile
          key={o.id}
          o={o}
          branchName={branchName}
          onOpen={() => open(o.id)}
        />
      ))}
      {!orders.length && <div className="column-empty">No orders</div>}
    </div>
  );
}
function sound() {
  try {
    const a = new AudioContext();
    const osc = a.createOscillator(),
      g = a.createGain();
    osc.connect(g);
    g.connect(a.destination);
    osc.frequency.value = 660;
    g.gain.setValueAtTime(0.06, a.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, a.currentTime + 0.22);
    osc.start();
    osc.stop(a.currentTime + 0.23);
    osc.onended = () => void a.close();
  } catch {}
}
function useLive(branch: number | null) {
  const qc = useQueryClient();
  const seen = useRef<Set<number> | null>(null);
  const data = useData<Row[]>(
    "/orders?" + query(branch) + "&limit=200&live=true",
    true,
    5000,
  );
  useEffect(() => {
    seen.current = null;
    const es = new EventSource(
      "/api/v1" + panel("/orders/stream") + (branch ? "?branch=" + branch : ""),
    );
    const update = () =>
      void qc.invalidateQueries({
        predicate: (q) => String(q.queryKey[0]).startsWith("/orders?"),
      });
    es.addEventListener("orders", update);
    return () => es.close();
  }, [branch, qc]);
  useEffect(() => {
    if (!data.data) return;
    const ids = new Set(data.data.map((o) => o.id));
    if (seen.current) {
      for (const o of data.data)
        if (o.status === "placed" && !o.is_demo && !seen.current.has(o.id)) {
          toast.info("New order " + o.order_number);
          sound();
        }
    }
    seen.current = ids;
  }, [data.data]);
  return data;
}
const stages = [
  "placed",
  "accepted",
  "preparing",
  "ready",
  "served",
  "picked_up",
  "out_for_delivery",
  "delivered",
  "completed",
];
export function Orders({ branch, branchName, user }: PageProps) {
  const [params, setParams] = useSearchParams();
  const [view, setView] = useState<"board" | "table">("board");
  const [selected, setSelected] = useState<number | null>(null);
  useEffect(() => {
    if (params.get("order")) setSelected(+params.get("order")!);
  }, [params]);
  const [search, setSearch] = useState(params.get("search") ?? "");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const live = useLive(branch);
  const action = useAction();
  const [cancel, setCancel] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  useEffect(() => {
    if (params.get("search")) {
      setSearch(params.get("search")!);
      setView("table");
    }
  }, [params]);
  const tableQuery = new URLSearchParams({
    limit: "500",
    ...(branch ? { branch: String(branch) } : {}),
    ...(start ? { start } : {}),
    ...(end ? { end } : {}),
    ...(status ? { status } : {}),
    ...(type ? { type } : {}),
    ...(search ? { search } : {}),
  }).toString();
  const table = useData<Row[]>("/orders?" + tableQuery, view === "table", 5000);
  const filtered = ((view === "table" ? table.data : live.data) ?? []).filter(
    (o) =>
      (!status || o.status === status) &&
      (!type || o.order_type === type) &&
      (!search ||
        [o.order_number, o.reference, o.phone].some((v) =>
          String(v ?? "")
            .toLowerCase()
            .includes(search.toLowerCase()),
        )) &&
      (!start || o.placed_at?.slice(0, 10) >= start) &&
      (!end || o.placed_at?.slice(0, 10) <= end),
  );
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 8 } }),
  );
  function move(id: number, to: string) {
    const o = filtered.find((x) => x.id === id);
    if (!o || !nextMoves(o).includes(to)) return;
    if (to === "cancelled") {
      setCancel(id);
      return;
    }
    action.mutate({
      path: "/orders/" + id + "/status",
      method: "PATCH",
      data: { status: to },
    });
  }
  function onDragEnd(e: DragEndEvent) {
    if (e.over) move(+e.active.id, String(e.over.id));
  }
  const activeStages = [
    "placed",
    "accepted",
    "preparing",
    "ready",
    "served",
    "picked_up",
    "out_for_delivery",
    "delivered",
    "completed",
  ];
  return (
    <>
      <PageHead
        title="Orders"
        subtitle="Manage live orders across your restaurant."
        actions={
          <div className="segmented">
            <button
              className={view === "board" ? "selected" : ""}
              onClick={() => setView("board")}
            >
              <Columns3 size={16} /> Board
            </button>
            <button
              className={view === "table" ? "selected" : ""}
              onClick={() => setView("table")}
            >
              <Table2 size={16} /> Table
            </button>
          </div>
        }
      />
      <div className="filters">
        <div className="search-field">
          <Search size={16} />
          <input
            placeholder="Search order or phone"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {[...stages, "cancelled"].map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
        <select value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">All types</option>
          {["dine_in", "takeaway", "delivery"].map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
        <input
          aria-label="From date"
          type="date"
          value={start}
          onChange={(e) => setStart(e.target.value)}
        />
        <input
          aria-label="To date"
          type="date"
          value={end}
          onChange={(e) => setEnd(e.target.value)}
        />
        <a
          className="btn btn-outline"
          href={
            "/api/v1" +
            panel("/orders.csv") +
            "?" +
            new URLSearchParams({
              from: start || day(-29),
              to: end || day(),
              ...(branch ? { branch: String(branch) } : {}),
            })
          }
        >
          Export CSV
        </a>
      </div>
      {(view === "table" ? table : live).isLoading ? (
        <Loading />
      ) : (view === "table" ? table : live).error ? (
        <ErrorBox error={(view === "table" ? table : live).error} />
      ) : view === "board" ? (
        <DndContext sensors={sensors} onDragEnd={onDragEnd}>
          <div className="kanban">
            {activeStages
              .filter(
                (s) =>
                  ["placed", "accepted", "preparing", "ready"].includes(s) ||
                  filtered.some((o) => o.status === s),
              )
              .map((s) => (
                <Column
                  key={s}
                  status={s}
                  orders={filtered.filter((o) => o.status === s)}
                  branchName={branchName}
                  open={setSelected}
                />
              ))}
          </div>
        </DndContext>
      ) : (
        <Panel>
          <DataTable
            rows={filtered}
            onRow={(o) => setSelected(o.id)}
            columns={[
              {
                key: "order_number",
                title: "Order",
                render: (o) => <OrderCell o={o} />,
              },
              {
                key: "branch_id",
                title: "Branch",
                render: (o) => branchName(o.branch_id),
              },
              {
                key: "order_type",
                title: "Type",
                render: (o) => label(o.order_type ?? o.fulfillment),
              },
              {
                key: "status",
                title: "Status",
                render: (o) => <Status value={o.status} />,
              },
              {
                key: "total_pkr",
                title: "Total",
                render: (o) => money(o.total_pkr),
              },
            ]}
          />
        </Panel>
      )}
      <OrderDrawer
        id={selected}
        close={() => setSelected(null)}
        branchName={branchName}
        user={user}
        move={move}
      />
      <Modal
        open={cancel !== null}
        onOpenChange={(v) => {
          if (!v) setCancel(null);
        }}
        title="Cancel order"
        description="Provide a reason for the cancellation."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            action.mutate(
              {
                path: "/orders/" + cancel + "/status",
                method: "PATCH",
                data: { status: "cancelled", note: reason },
              },
              {
                onSuccess: () => {
                  setCancel(null);
                  setReason("");
                },
              },
            );
          }}
        >
          <label>
            Reason
            <textarea
              required
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <Button variant="danger">Confirm cancellation</Button>
        </form>
      </Modal>
    </>
  );
}
function OrderDrawer({
  id,
  close,
  branchName,
  user,
  move,
}: {
  id: number | null;
  close: () => void;
  branchName: (n: number) => string;
  user: PageProps["user"];
  move: (id: number, status: string) => void;
}) {
  const detail = useData<Row>("/orders/" + id, id !== null);
  const [note, setNote] = useState("");
  const [print, setPrint] = useState<"kitchen" | "receipt" | null>(null);
  const action = useAction();
  const d = detail.data,
    o = d?.order;
  function printView(kind: "kitchen" | "receipt") {
    setPrint(kind);
    setTimeout(() => {
      window.print();
      setPrint(null);
    }, 80);
  }
  return (
    <>
      <Modal
        open={id !== null}
        onOpenChange={(v) => {
          if (!v) close();
        }}
        title={o?.order_number ?? "Order details"}
        description={
          o
            ? branchName(o.branch_id) + " · " + dateTime(o.placed_at)
            : "Order details"
        }
        drawer
      >
        {detail.isLoading ? (
          <Loading />
        ) : detail.error ? (
          <ErrorBox error={detail.error} />
        ) : (
          o && (
            <div className="detail-stack">
              <Status value={o.status} />
              <div className="detail-grid">
                <div>
                  <small>Order type</small>
                  <strong>{label(o.order_type ?? o.fulfillment)}</strong>
                </div>
                <div>
                  <small>Customer</small>
                  <strong>{o.customer_name ?? "Kitchen order"}</strong>
                </div>
              </div>
              <Panel title="Items">
                {d.lines.map((l: Row) => (
                  <div className="list-row" key={l.id}>
                    <span>
                      {l.quantity} × {l.item_name}
                    </span>
                    <b>{money(l.line_total)}</b>
                  </div>
                ))}
              </Panel>
              {o.special_instructions && <p>{o.special_instructions}</p>}
              {user.role !== "kitchen" && (
                <div className="detail-grid">
                  <div>
                    <small>Subtotal</small>
                    <strong>{money(o.subtotal)}</strong>
                  </div>
                  <div>
                    <small>Total including GST</small>
                    <strong>{money(o.total_pkr)}</strong>
                  </div>
                </div>
              )}
              <div className="button-row">
                {nextMoves(o)
                  .filter(
                    (s) =>
                      user.role !== "kitchen" ||
                      ["preparing", "ready"].includes(s),
                  )
                  .map((s) => (
                    <Button
                      key={s}
                      variant={s === "cancelled" ? "danger" : "default"}
                      onClick={() => move(o.id, s)}
                    >
                      {label(s)}
                    </Button>
                  ))}
              </div>
              {user.role !== "kitchen" && (
                <>
                  <div className="button-row">
                    <Button
                      variant="outline"
                      onClick={() => printView("kitchen")}
                    >
                      <Printer size={16} /> Kitchen ticket
                    </Button>
                    <Button
                      variant="outline"
                      onClick={() => printView("receipt")}
                    >
                      <ReceiptText size={16} /> Receipt
                    </Button>
                  </div>
                  <Panel title="Status timeline">
                    {d.history.map((h: Row) => (
                      <div className="list-row" key={h.id}>
                        <span>{label(h.to_status)}</span>
                        <small>{dateTime(h.created_at)}</small>
                      </div>
                    ))}
                  </Panel>
                  <Panel title="Internal notes">
                    {d.notes.map((n: Row) => (
                      <p key={n.id}>{n.note}</p>
                    ))}
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        action.mutate(
                          {
                            path: "/orders/" + id + "/notes",
                            method: "POST",
                            data: { note },
                          },
                          { onSuccess: () => setNote("") },
                        );
                      }}
                    >
                      <textarea
                        required
                        value={note}
                        onChange={(e) => setNote(e.target.value)}
                        placeholder="Add a staff note"
                      />
                      <Button>Add note</Button>
                    </form>
                  </Panel>
                </>
              )}
            </div>
          )
        )}
      </Modal>
      {print && o && (
        <div className="print-ticket">
          <h2>Urban Tandoor</h2>
          <h3>{print === "kitchen" ? "Kitchen ticket" : "Receipt"}</h3>
          <p>
            {o.order_number} · {branchName(o.branch_id)}
          </p>
          {d.lines.map((l: Row) => (
            <p key={l.id}>
              {l.quantity} × {l.item_name}{" "}
              {print === "receipt" && money(l.line_total)}
            </p>
          ))}
          {print === "receipt" && (
            <>
              <p>GST {money(o.gst_amount)}</p>
              <strong>Total {money(o.total_pkr)}</strong>
            </>
          )}
          {o.special_instructions && <p>{o.special_instructions}</p>}
        </div>
      )}
    </>
  );
}
export function Kitchen({ branch, branchName }: PageProps) {
  const live = useLive(branch);
  const action = useAction();
  const rows = (live.data ?? []).filter((o) =>
    ["accepted", "preparing", "ready"].includes(o.status),
  );
  return (
    <div className="kitchen-mode">
      <PageHead
        title="Kitchen mode"
        subtitle="Large, live order cards for the kitchen tablet."
        actions={
          <>
            <Badge tone="green">
              <ChefHat size={16} /> Live board
            </Badge>
            <Button
              variant="outline"
              onClick={(e) => {
                const el = e.currentTarget.closest(
                  ".kitchen-mode",
                ) as HTMLElement;
                if (document.fullscreenElement) void document.exitFullscreen();
                else void el.requestFullscreen();
              }}
            >
              Full screen
            </Button>
          </>
        }
      />
      {live.isLoading ? (
        <Loading />
      ) : !rows.length ? (
        <Empty
          title="Kitchen is clear"
          text="Incoming accepted orders will appear here."
        />
      ) : (
        <div className="kitchen-grid">
          {rows.map((o) => (
            <Panel key={o.id}>
              <div className="tile-top">
                <h2>{o.order_number}</h2>
                <Status value={o.status} />
              </div>
              <p>
                {branchName(o.branch_id)} · {label(o.order_type)}{" "}
                {o.is_demo && " · Demo"}
              </p>
              <OrderKitchenItems id={o.id} />
              <div className="button-row">
                {o.status === "accepted" && (
                  <Button
                    onClick={() =>
                      action.mutate({
                        path: "/orders/" + o.id + "/status",
                        method: "PATCH",
                        data: { status: "preparing" },
                      })
                    }
                  >
                    Start preparing
                  </Button>
                )}
                {o.status === "preparing" && (
                  <Button
                    onClick={() =>
                      action.mutate({
                        path: "/orders/" + o.id + "/status",
                        method: "PATCH",
                        data: { status: "ready" },
                      })
                    }
                  >
                    Mark ready
                  </Button>
                )}
              </div>
            </Panel>
          ))}
        </div>
      )}
    </div>
  );
}
function OrderKitchenItems({ id }: { id: number }) {
  const d = useData<Row>("/orders/" + id);
  return (
    <div className="kitchen-items">
      {d.data?.lines?.map((l: Row) => (
        <strong key={l.id}>
          {l.quantity} × {l.item_name}
        </strong>
      ))}
      {d.data?.order?.special_instructions && (
        <p>{d.data.order.special_instructions}</p>
      )}
    </div>
  );
}
