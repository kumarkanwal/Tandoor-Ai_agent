import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  Plus,
  Download,
  Search,
  UserRound,
  MessageSquare,
  ShieldCheck,
  RotateCcw,
  Settings2,
} from "lucide-react";
import { toast } from "sonner";
import { api, send, panel, day, money, label, dateTime, type Row } from "./api";
import {
  Button,
  Modal,
  PageHead,
  Panel,
  Loading,
  ErrorBox,
  Empty,
  Badge,
  useData,
  useAction,
} from "./ui";
import { DataTable } from "./table";
import { Status } from "./operations";
import { RevenueChart, TypeChart, TopChart } from "./charts";
import type { PageProps } from "./workspace";

export function Reports({ branch }: PageProps) {
  const [start, setStart] = useState(day(-6)),
    [end, setEnd] = useState(day());
  const params = new URLSearchParams({
    from: start,
    to: end,
    ...(branch ? { branch: String(branch) } : {}),
  }).toString();
  const q = useData<Row>("/reports?" + params, !!start && !!end);
  return (
    <>
      <PageHead
        title="Reports"
        subtitle="Understand sales, demand and service trends."
        actions={
          <a
            className="btn btn-outline"
            href={"/api/v1" + panel("/orders.csv?") + params}
          >
            <Download size={16} /> Export CSV
          </a>
        }
      />
      <div className="filters">
        <label>
          From
          <input
            type="date"
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
        </label>
        <label>
          To
          <input
            type="date"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
      </div>
      {q.isLoading ? (
        <Loading />
      ) : q.error ? (
        <ErrorBox error={q.error} />
      ) : (
        q.data && (
          <>
            <div className="metrics">
              {[
                ["Revenue", money(q.data.revenue)],
                ["Orders", q.data.orders],
                ["Average order", money(q.data.average)],
                ["Cancelled", q.data.cancelled],
              ].map(([k, v]) => (
                <div className="metric" key={k}>
                  <div className="metric-value">{v}</div>
                  <div className="metric-label">{k}</div>
                </div>
              ))}
            </div>
            <div className="dashboard-grid">
              <Panel title="Revenue by day">
                <RevenueChart
                  data={q.data.by_day.map((d: Row) => ({
                    ...d,
                    revenue: +d.revenue,
                  }))}
                />
              </Panel>
              <Panel title="Orders by type">
                <TypeChart data={q.data.by_type} />
              </Panel>
            </div>
            <div className="dashboard-grid">
              <Panel title="Top dishes">
                <TopChart data={q.data.top_quantity} />
              </Panel>
              <Panel title="Revenue by branch">
                <div className="panel-pad">
                  {q.data.by_branch.map((r: Row) => (
                    <div className="list-row" key={r.branch_id}>
                      <span>Branch {r.branch_id}</span>
                      <strong>{money(r.revenue)}</strong>
                    </div>
                  ))}
                </div>
              </Panel>
            </div>
            <Panel title="Orders by hour" subtitle="Pakistan time">
              <div className="hour-bars">
                {q.data.by_hour.map((r: Row) => (
                  <div
                    key={r.hour}
                    title={r.hour + ":00 · " + r.count}
                    style={{
                      height:
                        Math.max(
                          3,
                          (r.count /
                            Math.max(
                              1,
                              ...q.data!.by_hour.map((x: Row) => x.count),
                            )) *
                            100,
                        ) + "%",
                    }}
                  >
                    <span>{r.hour}</span>
                  </div>
                ))}
              </div>
            </Panel>
            <Panel title="Top dishes by revenue">
              <DataTable
                rows={q.data.top_revenue}
                columns={[
                  { key: "name", title: "Dish" },
                  { key: "quantity", title: "Quantity" },
                  {
                    key: "revenue",
                    title: "Revenue",
                    render: (r) => money(r.revenue),
                  },
                ]}
              />
            </Panel>
            <p className="muted">
              Revenue change versus previous period{" "}
              {q.data.comparison.revenue === null
                ? "is unavailable"
                : q.data.comparison.revenue + "%"}
              . Order change{" "}
              {q.data.comparison.orders === null
                ? "is unavailable"
                : q.data.comparison.orders + "%"}
              .
            </p>
          </>
        )
      )}
    </>
  );
}
export function Customers({ branch }: PageProps) {
  const q = useData<Row[]>("/customers" + (branch ? "?branch=" + branch : ""));
  const [id, setId] = useState<number | null>(null);
  const detail = useData<Row>(
    "/customers/" + id + (branch ? "?branch=" + branch : ""),
    id !== null,
  );
  return (
    <>
      <PageHead
        title="Customers"
        subtitle="Customer activity and order history."
      />
      <Panel title="Customer directory">
        {q.isLoading ? (
          <Loading />
        ) : q.error ? (
          <ErrorBox error={q.error} />
        ) : (
          <DataTable
            rows={q.data ?? []}
            onRow={(r) => setId(r.id)}
            columns={[
              { key: "name", title: "Customer" },
              { key: "phone", title: "Phone" },
              { key: "count", title: "Orders" },
              {
                key: "total",
                title: "Total spent",
                render: (r) => money(r.total),
              },
              {
                key: "last",
                title: "Last order",
                render: (r) => dateTime(r.last),
              },
            ]}
          />
        )}
      </Panel>
      <Modal
        open={id !== null}
        onOpenChange={(v) => {
          if (!v) setId(null);
        }}
        title="Customer details"
        drawer
      >
        {detail.isLoading ? (
          <Loading />
        ) : (
          detail.data && (
            <>
              <Panel title="Favourite dishes">
                {detail.data.favourites.map(([n, c]: [string, number]) => (
                  <div className="list-row" key={n}>
                    {n}
                    <b>{c}</b>
                  </div>
                ))}
              </Panel>
              <Panel title="Order history">
                {detail.data.orders.map((o: Row) => (
                  <div className="list-row" key={o.id}>
                    <span>{o.order_number}</span>
                    <Status value={o.status} />
                    <b>{money(o.total_pkr)}</b>
                  </div>
                ))}
              </Panel>
            </>
          )
        )}
      </Modal>
    </>
  );
}
export function Conversations({ branch }: PageProps) {
  const q = useData<Row[]>(
    "/conversations" + (branch ? "?branch=" + branch : ""),
  );
  const [id, setId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("session"),
  );
  const detail = useData<Row[]>("/conversations/" + id, id !== null);
  return (
    <>
      <PageHead
        title="Conversations"
        subtitle="Inspect guest conversations and tool activity."
      />
      <Panel title="Chat sessions">
        {q.isLoading ? (
          <Loading />
        ) : q.error ? (
          <ErrorBox error={q.error} />
        ) : (
          <DataTable
            rows={q.data ?? []}
            onRow={(r) => setId(r.id)}
            columns={[
              { key: "id", title: "Session", render: (r) => r.id.slice(0, 12) },
              {
                key: "created_at",
                title: "Started",
                render: (r) => dateTime(r.created_at),
              },
              { key: "branch_id", title: "Branch" },
              {
                key: "stage",
                title: "Stage",
                render: (r) => <Badge>{label(r.stage)}</Badge>,
              },
            ]}
          />
        )}
      </Panel>
      <Modal
        open={!!id}
        onOpenChange={(v) => {
          if (!v) setId(null);
        }}
        title="Conversation"
        description={id ?? ""}
        drawer
      >
        <div className="transcript">
          {detail.data?.map((m) => (
            <div className={"bubble " + m.role} key={m.id}>
              <small>
                {label(m.role)} · {dateTime(m.created_at)}
              </small>
              {m.content}
              {m.tool_name && <Badge>{m.tool_name}</Badge>}
            </div>
          ))}
        </div>
      </Modal>
    </>
  );
}
export function Tickets({ branch }: PageProps) {
  const q = useData<Row[]>("/tickets" + (branch ? "?branch=" + branch : ""));
  const action = useAction();
  const assignees = useData<Row[]>("/assignees");
  const navigate = useNavigate();
  const [selected, setSelected] = useState<Row | null>(null);
  return (
    <>
      <PageHead
        title="Tickets"
        subtitle="Manage guest requests, complaints and feedback."
      />
      <Panel title="Support tickets">
        {q.isLoading ? (
          <Loading />
        ) : q.error ? (
          <ErrorBox error={q.error} />
        ) : (
          <DataTable
            rows={q.data ?? []}
            onRow={setSelected}
            columns={[
              { key: "id", title: "Ticket", render: (r) => "#" + r.id },
              { key: "type", title: "Type", render: (r) => label(r.type) },
              { key: "message", title: "Message" },
              {
                key: "status",
                title: "Status",
                render: (r) => <Status value={r.status} />,
              },
            ]}
          />
        )}
      </Panel>
      <Modal
        open={!!selected}
        onOpenChange={(v) => {
          if (!v) setSelected(null);
        }}
        title={"Ticket #" + (selected?.id ?? "")}
        drawer
      >
        {selected && (
          <>
            <Badge>{selected.status}</Badge>
            <p>{selected.message}</p>
            <Button
              variant="outline"
              onClick={() =>
                navigate("/conversations?session=" + selected.session_id)
              }
            >
              View conversation
            </Button>
            {selected.order_id && (
              <Button
                variant="outline"
                onClick={() => navigate("/orders?order=" + selected.order_id)}
              >
                View order
              </Button>
            )}
            <label>
              Assigned to
              <select
                value={selected.assigned_to ?? ""}
                onChange={(e) =>
                  action.mutate(
                    {
                      path: "/tickets/" + selected.id,
                      method: "PATCH",
                      data: {
                        assigned_to: e.target.value ? +e.target.value : null,
                      },
                    },
                    {
                      onSuccess: () =>
                        setSelected({
                          ...selected,
                          assigned_to: e.target.value ? +e.target.value : null,
                        }),
                    },
                  )
                }
              >
                <option value="">Unassigned</option>
                {assignees.data?.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
            <Button
              onClick={() =>
                action.mutate(
                  {
                    path: "/tickets/" + selected.id,
                    method: "PATCH",
                    data: {
                      status: selected.status === "open" ? "resolved" : "open",
                    },
                  },
                  { onSuccess: () => setSelected(null) },
                )
              }
            >
              {selected.status === "open" ? "Resolve ticket" : "Reopen ticket"}
            </Button>
          </>
        )}
      </Modal>
    </>
  );
}
export function StaffPage() {
  const q = useData<Row[]>("/staff");
  const branches = useData<Row[]>("/branches");
  const action = useAction();
  const qc = useQueryClient();
  const [edit, setEdit] = useState<Row | null>(null);
  const [form, setForm] = useState<Row>({});
  const [secret, setSecret] = useState("");
  const [confirm, setConfirm] = useState<"reset" | "disable" | null>(null);
  function open(r: Row) {
    setForm(
      r.id
        ? { ...r }
        : {
            name: "",
            email: "",
            role: "manager",
            branch_id: null,
            is_active: true,
          },
    );
    setEdit(r);
  }
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      const body = {
        name: form.name,
        email: form.email,
        role: form.role,
        branch_id: form.role === "owner" ? null : form.branch_id,
        is_active: form.is_active,
      };
      const r = await send(
        panel(edit?.id ? "/staff/" + edit.id : "/staff"),
        edit?.id ? "PATCH" : "POST",
        body,
      );
      if (r.temporary_password) setSecret(r.temporary_password);
      setEdit(null);
      void qc.invalidateQueries();
      toast.success("Staff account saved");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  async function confirmed() {
    if (!edit) return;
    try {
      if (confirm === "reset") {
        const r = await send(panel("/staff/" + edit.id + "/reset"), "POST");
        setSecret(r.temporary_password);
      } else
        await send(panel("/staff/" + edit.id), "PATCH", {
          name: edit.name,
          email: edit.email,
          role: edit.role,
          branch_id: edit.branch_id,
          is_active: false,
        });
      setConfirm(null);
      setEdit(null);
      void qc.invalidateQueries();
      toast.success("Staff account updated");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  return (
    <>
      <PageHead
        title="Staff"
        subtitle="Manage access to the restaurant workspace."
        actions={
          <Button onClick={() => open({})}>
            <Plus size={16} /> Add staff
          </Button>
        }
      />
      <Panel title="Staff accounts">
        {q.isLoading ? (
          <Loading />
        ) : q.error ? (
          <ErrorBox error={q.error} />
        ) : (
          <DataTable
            rows={q.data ?? []}
            onRow={open}
            columns={[
              { key: "name", title: "Name" },
              { key: "email", title: "Email" },
              {
                key: "role",
                title: "Role",
                render: (r) => <Badge>{label(r.role)}</Badge>,
              },
              {
                key: "branch_id",
                title: "Branch",
                render: (r) =>
                  branches.data?.find((b) => b.id === r.branch_id)?.name ??
                  "All branches",
              },
              {
                key: "is_active",
                title: "Status",
                render: (r) => (
                  <Badge tone={r.is_active ? "green" : "red"}>
                    {r.is_active ? "Active" : "Inactive"}
                  </Badge>
                ),
              },
            ]}
          />
        )}
      </Panel>
      <Modal
        open={!!edit}
        onOpenChange={(v) => {
          if (!v) setEdit(null);
        }}
        title={edit?.id ? "Edit staff" : "Add staff"}
        drawer
      >
        <form onSubmit={save}>
          {["name", "email"].map((k) => (
            <label key={k}>
              {label(k)}
              <input
                required
                type={k === "email" ? "email" : "text"}
                disabled={k === "email" && !!edit?.id}
                value={form[k] ?? ""}
                onChange={(e) => setForm({ ...form, [k]: e.target.value })}
              />
            </label>
          ))}
          <label>
            Role
            <select
              value={form.role ?? "manager"}
              onChange={(e) =>
                setForm({ ...form, role: e.target.value, branch_id: null })
              }
            >
              {["owner", "manager", "kitchen"].map((r) => (
                <option key={r} value={r}>
                  {label(r)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Branch
            <select
              required={form.role === "kitchen"}
              disabled={form.role === "owner"}
              value={form.branch_id ?? ""}
              onChange={(e) =>
                setForm({
                  ...form,
                  branch_id: e.target.value ? +e.target.value : null,
                })
              }
            >
              <option value="">All branches</option>
              {branches.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
          <label className="check-label">
            <input
              type="checkbox"
              checked={form.is_active ?? true}
              onChange={(e) =>
                setForm({ ...form, is_active: e.target.checked })
              }
            />{" "}
            Active
          </label>
          <div className="button-row">
            <Button>Save account</Button>
            {edit?.id && (
              <>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setConfirm("reset")}
                >
                  <RotateCcw size={15} /> Reset password
                </Button>
                <Button
                  type="button"
                  variant="danger"
                  onClick={() => setConfirm("disable")}
                >
                  Deactivate
                </Button>
              </>
            )}
          </div>
        </form>
      </Modal>
      <Modal
        open={!!confirm}
        onOpenChange={(v) => {
          if (!v) setConfirm(null);
        }}
        title={confirm === "reset" ? "Reset password?" : "Deactivate staff?"}
        description="This will revoke the account’s active sessions."
      >
        <Button variant="danger" onClick={() => void confirmed()}>
          Confirm
        </Button>
      </Modal>
      <Modal
        open={!!secret}
        onOpenChange={(v) => {
          if (!v) setSecret("");
        }}
        title="Temporary password"
        description="Share this securely with the staff member. It is shown once."
      >
        <code className="secret">{secret}</code>
        <Button
          onClick={() => {
            void navigator.clipboard.writeText(secret);
            toast.success("Copied");
          }}
        >
          Copy password
        </Button>
      </Modal>
    </>
  );
}
export function SettingsPage() {
  const q = useData<Record<string, string>>("/settings");
  const branches = useData<Row[]>("/branches");
  const action = useAction();
  const [values, setValues] = useState<Record<string, string>>({});
  const keys = [
    ["GST_RATE", "GST rate (0–1)"],
    ["DELIVERY_FEE_PKR", "Delivery fee (Rs)"],
    ["FREE_DELIVERY_THRESHOLD_PKR", "Free delivery threshold (Rs)"],
    ["DELIVERY_MIN_ORDER_PKR", "Minimum delivery order (Rs)"],
    ["GREETING", "Chat greeting"],
    ...(branches.data ?? []).map((b) => [
      "BRANCH_PHONE_" + b.id,
      b.name + " phone",
    ]),
  ];
  return (
    <>
      <PageHead
        title="Settings"
        subtitle="Configure business rules and guest contact details."
      />
      <Panel title="Business settings">
        {q.isLoading ? (
          <Loading />
        ) : (
          <div className="panel-pad settings-list">
            {keys.map(([k, title]) => (
              <form
                key={k}
                onSubmit={(e) => {
                  e.preventDefault();
                  action.mutate(
                    {
                      path: "/settings/" + k,
                      method: "PUT",
                      data: { value: values[k] ?? q.data?.[k] ?? "" },
                    },
                    {
                      onSuccess: () =>
                        setValues((v) => {
                          const n = { ...v };
                          delete n[k];
                          return n;
                        }),
                    },
                  );
                }}
              >
                <label>
                  {title}
                  {k === "GREETING" ? (
                    <textarea
                      value={values[k] ?? q.data?.[k] ?? ""}
                      onChange={(e) =>
                        setValues({ ...values, [k]: e.target.value })
                      }
                    />
                  ) : (
                    <input
                      required
                      value={values[k] ?? q.data?.[k] ?? ""}
                      onChange={(e) =>
                        setValues({ ...values, [k]: e.target.value })
                      }
                    />
                  )}
                </label>
                <Button disabled={values[k] === undefined}>Save</Button>
              </form>
            ))}
          </div>
        )}
      </Panel>
    </>
  );
}
export function AuditPage() {
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const params = new URLSearchParams({
    ...(entity && { entity }),
    ...(action && { action }),
  }).toString();
  const q = useData<Row[]>("/audit?" + params);
  return (
    <>
      <PageHead
        title="Audit log"
        subtitle="Review staff actions across the workspace."
      />
      <div className="filters">
        <input
          placeholder="Entity"
          value={entity}
          onChange={(e) => setEntity(e.target.value)}
        />
        <input
          placeholder="Action"
          value={action}
          onChange={(e) => setAction(e.target.value)}
        />
      </div>
      <Panel title="Recent activity">
        {q.isLoading ? (
          <Loading />
        ) : q.error ? (
          <ErrorBox error={q.error} />
        ) : (
          <DataTable
            rows={q.data ?? []}
            columns={[
              {
                key: "created_at",
                title: "Time",
                render: (r) => dateTime(r.created_at),
              },
              { key: "staff_user_id", title: "Staff ID" },
              { key: "action", title: "Action" },
              { key: "entity", title: "Entity" },
              { key: "entity_id", title: "Reference" },
            ]}
          />
        )}
      </Panel>
    </>
  );
}
