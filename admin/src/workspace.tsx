import { useEffect, useState, lazy, Suspense } from "react";
import {
  Routes,
  Route,
  Navigate,
  NavLink,
  useNavigate,
  useLocation,
} from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import {
  Flame,
  LayoutDashboard,
  Columns3,
  ChefHat,
  UtensilsCrossed,
  Link2,
  Users,
  MessagesSquare,
  LifeBuoy,
  ChartNoAxesCombined,
  UserCog,
  Settings2,
  ScrollText,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Bell,
  Sun,
  Moon,
  LogOut,
  KeyRound,
  ChevronDown,
  Menu as MenuIcon,
} from "lucide-react";
import { api, send, panel, type Staff, type Row } from "./api";
import {
  Button,
  Modal,
  Menu,
  Loading,
  ErrorBox,
  Badge,
  Panel,
  useData,
} from "./ui";
const Overview = lazy(() =>
  import("./operations").then((m) => ({ default: m.Overview })),
);
const Orders = lazy(() =>
  import("./operations").then((m) => ({ default: m.Orders })),
);
const Kitchen = lazy(() =>
  import("./operations").then((m) => ({ default: m.Kitchen })),
);
const MenuPage = lazy(() =>
  import("./menu-pages").then((m) => ({ default: m.MenuPage })),
);
const Pairings = lazy(() =>
  import("./menu-pages").then((m) => ({ default: m.Pairings })),
);
const Customers = lazy(() =>
  import("./management").then((m) => ({ default: m.Customers })),
);
const Conversations = lazy(() =>
  import("./management").then((m) => ({ default: m.Conversations })),
);
const Tickets = lazy(() =>
  import("./management").then((m) => ({ default: m.Tickets })),
);
const Reports = lazy(() =>
  import("./management").then((m) => ({ default: m.Reports })),
);
const StaffPage = lazy(() =>
  import("./management").then((m) => ({ default: m.StaffPage })),
);
const SettingsPage = lazy(() =>
  import("./management").then((m) => ({ default: m.SettingsPage })),
);
const AuditPage = lazy(() =>
  import("./management").then((m) => ({ default: m.AuditPage })),
);
import { toast } from "sonner";

const groups = [
  {
    name: "Workspace",
    items: [
      ["Overview", "/", LayoutDashboard],
      ["Orders", "/orders", Columns3],
      ["Kitchen mode", "/kitchen", ChefHat],
    ],
  },
  {
    name: "Restaurant",
    items: [
      ["Menu", "/menu", UtensilsCrossed],
      ["Pairings", "/pairings", Link2],
      ["Customers", "/customers", Users],
      ["Conversations", "/conversations", MessagesSquare],
      ["Tickets", "/tickets", LifeBuoy],
    ],
  },
  {
    name: "Management",
    items: [
      ["Reports", "/reports", ChartNoAxesCombined],
      ["Staff", "/staff", UserCog],
      ["Settings", "/settings", Settings2],
      ["Audit log", "/audit", ScrollText],
    ],
  },
] as const;
const links = groups.flatMap((g) => [...g.items]);
function allowed(role: Staff["role"], path: string) {
  if (role === "kitchen") return path === "/kitchen";
  if (["/staff", "/settings", "/audit"].includes(path)) return role === "owner";
  return true;
}
export function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark">
        <Flame size={23} strokeWidth={2.4} />
      </span>
      <div>
        <strong>Urban Tandoor</strong>
        <small>Restaurant workspace</small>
      </div>
    </div>
  );
}
export function Login({ onLogin }: { onLogin: (s: Staff) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="login-page">
      <div className="login-card">
        <Brand />
        <div className="login-divider" />
        <div className="eyebrow">STAFF WORKSPACE</div>
        <h1>Welcome back</h1>
        <p className="muted">Sign in to your restaurant workspace.</p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              onLogin(
                await send<Staff>("/auth/login", "POST", { email, password }),
              );
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Email address
            <input
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@restaurant.com"
            />
          </label>
          <label>
            Password
            <div className="password-field">
              <input
                type={show ? "text" : "password"}
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button type="button" onClick={() => setShow(!show)}>
                {show ? "Hide" : "Show"}
              </button>
            </div>
          </label>
          {error && <ErrorBox error={new Error(error)} />}
          <Button disabled={busy} type="submit">
            {busy ? "Signing in…" : "Sign in"}
          </Button>
        </form>
        <div className="login-footer">
          <KeyRound size={14} /> Secure staff access
        </div>
      </div>
    </div>
  );
}
function ChangePassword({
  user,
  onDone,
  onLogout,
}: {
  user: Staff;
  onDone: (s: Staff) => void;
  onLogout: () => void;
}) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="login-page">
      <div className="login-card">
        <Brand />
        <div className="login-divider" />
        <h1>Change password</h1>
        <p className="muted">
          {user.must_change_password
            ? "Set a new password to continue."
            : "Update your staff password."}
        </p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            try {
              onDone(
                await send<Staff>("/auth/change-password", "POST", {
                  current_password: current,
                  new_password: next,
                }),
              );
              toast.success("Password changed");
            } catch (err) {
              toast.error((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Current password
            <input
              required
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </label>
          <label>
            New password
            <input
              required
              minLength={12}
              maxLength={128}
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          </label>
          <small className="muted">At least 12 characters.</small>
          <Button disabled={busy}>Save password</Button>
          <Button type="button" variant="ghost" onClick={onLogout}>
            Sign out
          </Button>
        </form>
      </div>
    </div>
  );
}
export function App() {
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Staff>("/auth/me"),
    retry: false,
    staleTime: Infinity,
  });
  const [user, setUser] = useState<Staff | null | undefined>(undefined);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [branch, setBranch] = useState<number | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [palette, setPalette] = useState(false);
  const [notifications, setNotifications] = useState(false);
  const [password, setPassword] = useState(false);
  const [theme, setTheme] = useState(
    () => localStorage.getItem("utg-theme") ?? "light",
  );
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("utg-theme", theme);
  }, [theme]);
  useEffect(() => {
    if (user === undefined && me.isFetched) setUser(me.data ?? null);
  }, [me.isFetched, me.data, user]);
  useEffect(() => {
    const f = () => {
      setUser(null);
      qc.clear();
    };
    window.addEventListener("staff-expired", f);
    return () => window.removeEventListener("staff-expired", f);
  }, [qc]);
  const login = (u: Staff) => {
    setUser(u);
    setBranch(u.branch_id);
    setPassword(false);
    qc.setQueryData(["me"], u);
    navigate(u.role === "kitchen" ? "/kitchen" : "/");
  };
  const logout = async () => {
    try {
      await send("/auth/logout", "POST");
    } catch {}
    setUser(null);
    setPassword(false);
    setBranch(null);
    qc.clear();
    navigate("/");
  };
  useEffect(() => {
    if (user?.branch_id) setBranch(user.branch_id);
  }, [user]);
  useEffect(() => {
    let last = "";
    const handle = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((v) => !v);
        return;
      }
      if (
        (e.target as HTMLElement).matches(
          "input,textarea,select,[contenteditable]",
        )
      )
        return;
      if (last === "g" && ["o", "m"].includes(e.key)) {
        navigate(e.key === "o" ? "/orders" : "/menu");
        last = "";
        return;
      }
      last = e.key.toLowerCase();
      setTimeout(() => {
        last = "";
      }, 900);
    };
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, [navigate]);
  const branches = useData<Row[]>(
    "/branches",
    !!user && !user.must_change_password,
  );
  const orders = useData<Row[]>(
    "/orders" + (branch ? "?branch=" + branch : ""),
    !!user && !user.must_change_password,
    5000,
  );
  const newOrders = (orders.data ?? []).filter((o) => o.status === "placed");
  const branchName = (id: number) =>
    branches.data?.find((b) => b.id === id)?.name ?? "Branch " + id;
  const context = { user: user!, branch, branchName };
  if (user === undefined)
    return (
      <div className="center-load">
        <Loading />
      </div>
    );
  if (!user) return <Login onLogin={login} />;
  if (user.must_change_password || password)
    return (
      <ChangePassword
        user={user}
        onDone={(u) => {
          setUser(u);
          setPassword(false);
          qc.clear();
        }}
        onLogout={logout}
      />
    );
  const allowedLinks = links.filter((l) => allowed(user.role, l[1]));
  const current =
    allowedLinks.find((l) => l[1] === location.pathname)?.[0] ?? "Workspace";
  const protect = (path: string, element: React.ReactNode) =>
    allowed(user.role, path) ? (
      element
    ) : (
      <Navigate to={user.role === "kitchen" ? "/kitchen" : "/"} replace />
    );
  return (
    <div
      className={
        "app-shell " +
        (collapsed ? "collapsed " : "") +
        (mobile ? "mobile-open" : "")
      }
    >
      <aside className="sidebar">
        <div className="side-brand">
          <Brand />
          <Button
            variant="ghost"
            className="collapse-button"
            aria-label="Collapse sidebar"
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? (
              <PanelLeftOpen size={18} />
            ) : (
              <PanelLeftClose size={18} />
            )}
          </Button>
        </div>
        <nav>
          {groups.map((g) => (
            <div className="nav-group" key={g.name}>
              {g.items.some((l) => allowed(user.role, l[1])) && (
                <>
                  <div className="nav-caption">{g.name}</div>
                  {g.items
                    .filter((l) => allowed(user.role, l[1]))
                    .map(([name, path, Icon]) => (
                      <NavLink
                        key={path}
                        to={path}
                        end={path === "/"}
                        title={name}
                        onClick={() => setMobile(false)}
                        className={({ isActive }) =>
                          "nav-link " + (isActive ? "active" : "")
                        }
                      >
                        <Icon size={19} />
                        <span>{name}</span>
                        {name === "Orders" && newOrders.length > 0 && (
                          <b className="nav-count">{newOrders.length}</b>
                        )}
                      </NavLink>
                    ))}
                </>
              )}
            </div>
          ))}
        </nav>
        <div className="side-footer">
          <span className="online-dot" />
          <span>Workspace online</span>
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <div className="crumb">
            <Button
              className="mobile-menu"
              variant="ghost"
              aria-label="Open menu"
              onClick={() => setMobile(!mobile)}
            >
              <MenuIcon size={20} />
            </Button>
            <span>Workspace</span>
            <span className="slash">/</span>
            <strong>{current}</strong>
          </div>
          <div className="top-actions">
            <label className="branch-select">
              <span className="sr-only">Branch</span>
              <select
                value={branch ?? ""}
                disabled={user.branch_id !== null}
                onChange={(e) =>
                  setBranch(e.target.value ? +e.target.value : null)
                }
              >
                {user.branch_id === null && (
                  <option value="">All branches</option>
                )}
                {branches.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </label>
            {user.role !== "kitchen" && (
              <button
                className="search-trigger"
                onClick={() => setPalette(true)}
              >
                <Search size={17} />
                <span>Search workspace</span>
                <kbd>⌘ K</kbd>
              </button>
            )}
            <Button
              variant="ghost"
              aria-label="Notifications"
              className="icon-btn"
              onClick={() => setNotifications(true)}
            >
              <Bell size={19} />
              {newOrders.length > 0 && <i className="notification-dot" />}
            </Button>
            <Button
              variant="ghost"
              className="icon-btn"
              aria-label="Toggle color theme"
              onClick={() => setTheme(theme === "light" ? "dark" : "light")}
            >
              {theme === "light" ? <Moon size={19} /> : <Sun size={19} />}
            </Button>
            <Menu
              trigger={
                <>
                  <span className="avatar">
                    {user.name.slice(0, 1).toUpperCase()}
                  </span>
                  <span className="user-label">
                    <strong>{user.name}</strong>
                    <small>{user.role}</small>
                  </span>
                </>
              }
              items={[
                { label: "Change password", onClick: () => setPassword(true) },
                { label: "Sign out", onClick: () => void logout() },
              ]}
            />
          </div>
        </header>
        <main className="content">
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route
                path="/"
                element={protect("/", <Overview {...context} />)}
              />
              <Route
                path="/orders"
                element={protect("/orders", <Orders {...context} />)}
              />
              <Route
                path="/kitchen"
                element={protect("/kitchen", <Kitchen {...context} />)}
              />
              <Route
                path="/menu"
                element={protect("/menu", <MenuPage {...context} />)}
              />
              <Route
                path="/pairings"
                element={protect("/pairings", <Pairings {...context} />)}
              />
              <Route
                path="/customers"
                element={protect("/customers", <Customers {...context} />)}
              />
              <Route
                path="/conversations"
                element={protect(
                  "/conversations",
                  <Conversations {...context} />,
                )}
              />
              <Route
                path="/tickets"
                element={protect("/tickets", <Tickets {...context} />)}
              />
              <Route
                path="/reports"
                element={protect("/reports", <Reports {...context} />)}
              />
              <Route path="/staff" element={protect("/staff", <StaffPage />)} />
              <Route
                path="/settings"
                element={protect("/settings", <SettingsPage />)}
              />
              <Route path="/audit" element={protect("/audit", <AuditPage />)} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </main>
      </div>
      <Modal
        open={palette}
        onOpenChange={setPalette}
        title="Search workspace"
        description="Jump to a page or find an order."
      >
        <Command className="command">
          <Command.Input
            autoFocus
            placeholder="Search pages or order numbers…"
          />
          <Command.List>
            <Command.Empty>No results found.</Command.Empty>
            <Command.Group heading="Pages">
              {allowedLinks.map(([name, path, Icon]) => (
                <Command.Item
                  key={path}
                  value={name}
                  onSelect={() => {
                    navigate(path);
                    setPalette(false);
                  }}
                >
                  <Icon size={17} />
                  {name}
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="Recent orders">
              {(orders.data ?? []).slice(0, 20).map((o) => (
                <Command.Item
                  key={o.id}
                  value={o.order_number ?? o.reference}
                  onSelect={() => {
                    navigate(
                      "/orders?search=" +
                        encodeURIComponent(o.order_number ?? o.reference),
                    );
                    setPalette(false);
                  }}
                >
                  {o.order_number ?? o.reference}
                </Command.Item>
              ))}
            </Command.Group>
          </Command.List>
        </Command>
      </Modal>
      <Modal
        open={notifications}
        onOpenChange={setNotifications}
        title="Notifications"
        description="New orders waiting for attention."
      >
        {newOrders.length ? (
          newOrders.map((o) => (
            <button
              className="list-row clickable"
              key={o.id}
              onClick={() => {
                navigate(
                  "/orders?search=" +
                    encodeURIComponent(o.order_number ?? o.reference),
                );
                setNotifications(false);
              }}
            >
              <span>{o.order_number ?? o.reference}</span>
              <Badge tone="orange">Placed</Badge>
            </button>
          ))
        ) : (
          <p className="muted">No new orders right now.</p>
        )}
      </Modal>
    </div>
  );
}
export type PageProps = {
  user: Staff;
  branch: number | null;
  branchName: (id: number) => string;
};
