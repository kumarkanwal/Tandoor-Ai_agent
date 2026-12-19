import { useState, useEffect, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  Plus,
  Search,
  ImagePlus,
  Upload,
  Trash2,
  Star,
  Check,
  Leaf,
} from "lucide-react";
import { toast } from "sonner";
import { api, panel, money, label, type Row } from "./api";
import {
  Button,
  Modal,
  PageHead,
  Panel,
  Loading,
  ErrorBox,
  Badge,
  useData,
  useAction,
} from "./ui";
import { DataTable } from "./table";
import type { PageProps } from "./workspace";
export function MenuPage({ branch, branchName, user }: PageProps) {
  const data = useData<Row>("/menu" + (branch ? "?branch=" + branch : ""));
  const branches = useData<Row[]>("/branches");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [course, setCourse] = useState("");
  const [availability, setAvailability] = useState("");
  const [edit, setEdit] = useState<Row | null>(null);
  const [bulk, setBulk] = useState(false);
  const [bulkBranch, setBulkBranch] = useState(0);
  const [bulkValue, setBulkValue] = useState(false);
  const action = useAction();
  const items: Row[] = data.data?.items ?? [],
    avail: Row[] = data.data?.availability ?? [];
  const categories = [
    ...new Set(items.map((i) => i.category).filter(Boolean)),
  ].sort();
  const isAvailable = (id: number, b: number) =>
    avail.find((a) => a.menu_item_id === id && a.branch_id === b)
      ?.is_available ?? false;
  const rows = items.filter(
    (i) =>
      i.is_active &&
      (!search ||
        [i.name, i.menu_code].some((s) =>
          String(s).toLowerCase().includes(search.toLowerCase()),
        )) &&
      (!category || i.category === category) &&
      (!course || i.course === course) &&
      (!availability ||
        (branches.data ?? []).some(
          (b) => isAvailable(i.id, b.id) === (availability === "available"),
        )),
  );
  function toggle(id: number, b: number, value: boolean) {
    action.mutate({
      path: "/availability",
      method: "POST",
      data: { branch_id: b, item_ids: [id], available: value },
    });
  }
  const branchCols = (branches.data ?? [])
    .filter((b) => !branch || b.id === branch)
    .map((b) => ({
      key: "b" + b.id,
      title: b.name,
      render: (i: Row) => (
        <button
          role="switch"
          aria-label={i.name + " at " + b.name}
          aria-checked={isAvailable(i.id, b.id)}
          className={"switch " + (isAvailable(i.id, b.id) ? "on" : "")}
          onClick={(e) => {
            e.stopPropagation();
            toggle(i.id, b.id, !isAvailable(i.id, b.id));
          }}
        >
          <span />
        </button>
      ),
    }));
  return (
    <>
      <PageHead
        title="Menu"
        subtitle="Manage dishes, prices and branch availability."
        actions={
          <>
            <Button variant="outline" onClick={() => setBulk(true)}>
              Bulk availability
            </Button>
            {user.branch_id === null && (
              <Button onClick={() => setEdit({})}>
                <Plus size={16} /> Add dish
              </Button>
            )}
          </>
        }
      />
      <div className="filters">
        <div className="search-field">
          <Search size={16} />
          <input
            placeholder="Search dishes"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={String(c)}>{String(c)}</option>
          ))}
        </select>
        <select value={course} onChange={(e) => setCourse(e.target.value)}>
          <option value="">All courses</option>
          {["starter", "main", "side", "bread", "drink", "dessert"].map((c) => (
            <option key={c} value={c}>
              {label(c)}
            </option>
          ))}
        </select>
        <select
          value={availability}
          onChange={(e) => setAvailability(e.target.value)}
        >
          <option value="">Availability</option>
          <option value="available">Available</option>
          <option value="unavailable">Unavailable</option>
        </select>
      </div>
      <Panel title="Menu catalogue" subtitle={rows.length + " dishes"}>
        {data.isLoading ? (
          <Loading />
        ) : data.error ? (
          <ErrorBox error={data.error} />
        ) : (
          <DataTable
            rows={rows}
            onRow={(i) => setEdit(i)}
            columns={[
              {
                key: "name",
                title: "Dish",
                render: (i) => (
                  <div className="dish-cell">
                    {i.image_url ? (
                      <img
                        src={i.image_url}
                        alt=""
                        onError={(e) => {
                          e.currentTarget.style.display = "none";
                        }}
                      />
                    ) : (
                      <span className="photo-fallback">
                        <ImagePlus size={18} />
                      </span>
                    )}
                    <div className="cell-stack">
                      <strong>{i.name}</strong>
                      <small>{i.category}</small>
                    </div>
                  </div>
                ),
              },
              {
                key: "price_pkr",
                title: "Price",
                render: (i) => money(i.price_pkr),
              },
              {
                key: "course",
                title: "Course",
                render: (i) => <Badge>{label(i.course ?? "—")}</Badge>,
              },
              {
                key: "spice_level",
                title: "Spice",
                render: (i) => i.spice_level ?? "—",
              },
              {
                key: "is_vegetarian",
                title: "Veg",
                render: (i) =>
                  i.is_vegetarian ? (
                    <Leaf size={16} className="positive" />
                  ) : (
                    "—"
                  ),
              },
              {
                key: "is_featured",
                title: "Featured",
                render: (i) =>
                  i.is_featured ? <Star size={16} className="accent" /> : "—",
              },
              ...branchCols,
            ]}
          />
        )}
      </Panel>
      <MenuEditor
        item={edit}
        close={() => setEdit(null)}
        editable={user.branch_id === null}
      />
      <Modal
        open={bulk}
        onOpenChange={setBulk}
        title="Bulk availability"
        description="Update a category at one branch."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            action.mutate(
              {
                path: "/availability",
                method: "POST",
                data: {
                  branch_id: bulkBranch || branch || branches.data?.[0]?.id,
                  category,
                  available: bulkValue,
                },
              },
              { onSuccess: () => setBulk(false) },
            );
          }}
        >
          <label>
            Category
            <select
              required
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">Choose category</option>
              {categories.map((c) => (
                <option key={String(c)}>{String(c)}</option>
              ))}
            </select>
          </label>
          <label>
            Branch
            <select
              value={bulkBranch || branch || branches.data?.[0]?.id || 0}
              onChange={(e) => setBulkBranch(+e.target.value)}
            >
              {branches.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Availability
            <select
              value={String(bulkValue)}
              onChange={(e) => setBulkValue(e.target.value === "true")}
            >
              <option value="true">Available</option>
              <option value="false">Unavailable</option>
            </select>
          </label>
          <Button>Apply to category</Button>
        </form>
      </Modal>
    </>
  );
}
function MenuEditor({
  item,
  close,
  editable,
}: {
  item: Row | null;
  close: () => void;
  editable: boolean;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [form, setForm] = useState<Row>({});
  const [file, setFile] = useState<Blob | null>(null);
  const [preview, setPreview] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const action = useAction();
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    setForm(item ? { ...item } : {});
    setFile(null);
    setPreview("");
  }, [item]);
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  async function loadFile(f?: File) {
    if (!f) return;
    if (!f.type.startsWith("image/")) {
      toast.error("Choose an image");
      return;
    }
    try {
      const bitmap = await createImageBitmap(f);
      const canvas = document.createElement("canvas");
      canvas.width = 800;
      canvas.height = 600;
      const ctx = canvas.getContext("2d")!;
      const w = Math.min(bitmap.width, (bitmap.height * 4) / 3),
        h = (w * 3) / 4;
      ctx.drawImage(
        bitmap,
        (bitmap.width - w) / 2,
        (bitmap.height - h) / 2,
        w,
        h,
        0,
        0,
        800,
        600,
      );
      bitmap.close();
      const blob = await new Promise<Blob | null>((r) =>
        canvas.toBlob(r, "image/webp", 0.85),
      );
      if (!blob) throw Error("Image conversion failed");
      setFile(blob);
      setPreview(URL.createObjectURL(blob));
    } catch {
      toast.error("Unable to read image");
    }
  }
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const fields = [
      "name",
      "category",
      "description",
      "price_pkr",
      "is_active",
      "serves_persons",
      "prep_time_minutes",
      "course",
      "spice_level",
      "is_vegetarian",
      "is_featured",
    ];
    const body: Row = {};
    for (const k of fields) if (form[k] !== undefined) body[k] = form[k];
    if (!item?.id) body.menu_code = form.menu_code;
    try {
      const saved = await api<Row>(
        panel(item?.id ? "/menu/" + item.id : "/menu"),
        { method: item?.id ? "PATCH" : "POST", body: JSON.stringify(body) },
      );
      if (file) {
        const fd = new FormData();
        fd.append("file", file, "dish.webp");
        await api(panel("/menu/" + saved.id + "/image"), {
          method: "POST",
          body: fd,
        });
      }
      toast.success("Dish saved");
      void qc.invalidateQueries();
      close();
    } catch (err) {
      toast.error((err as Error).message);
    }
  }
  const set = (k: string, v: unknown) => setForm((f) => ({ ...f, [k]: v }));
  return (
    <>
      <Modal
        open={item !== null}
        onOpenChange={(v) => {
          if (!v) close();
        }}
        title={item?.id ? "Edit dish" : "Add dish"}
        description="Dish details and photo"
        drawer
      >
        {item && (
          <form onSubmit={save}>
            <div
              className="upload-zone"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                void loadFile(e.dataTransfer.files[0]);
              }}
              onClick={() => input.current?.click()}
            >
              {preview || form.image_url ? (
                <img src={preview || form.image_url} alt="Dish preview" />
              ) : (
                <Upload size={22} />
              )}
              <strong>Drop a photo or choose a file</strong>
              <small>Center crop · 4:3</small>
              <input
                hidden
                ref={input}
                type="file"
                accept="image/*"
                onChange={(e) => void loadFile(e.target.files?.[0])}
              />
            </div>
            <fieldset disabled={!editable}>
              {!item.id && (
                <label>
                  Menu code
                  <input
                    required
                    value={form.menu_code ?? ""}
                    onChange={(e) => set("menu_code", e.target.value)}
                  />
                </label>
              )}
              <label>
                Dish name
                <input
                  required
                  value={form.name ?? ""}
                  onChange={(e) => set("name", e.target.value)}
                />
              </label>
              <div className="form-grid">
                <label>
                  Price (Rs)
                  <input
                    required
                    type="number"
                    min="0"
                    value={form.price_pkr ?? ""}
                    onChange={(e) => set("price_pkr", e.target.value)}
                  />
                </label>
                <label>
                  Category
                  <input
                    value={form.category ?? ""}
                    onChange={(e) => set("category", e.target.value)}
                  />
                </label>
              </div>
              <label>
                Description
                <textarea
                  value={form.description ?? ""}
                  onChange={(e) => set("description", e.target.value)}
                />
              </label>
              <div className="form-grid">
                <label>
                  Course
                  <select
                    value={form.course ?? "main"}
                    onChange={(e) => set("course", e.target.value)}
                  >
                    {[
                      "main",
                      "starter",
                      "side",
                      "bread",
                      "drink",
                      "dessert",
                    ].map((c) => (
                      <option key={c} value={c}>
                        {label(c)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Spice level
                  <select
                    value={form.spice_level ?? 0}
                    onChange={(e) => set("spice_level", +e.target.value)}
                  >
                    {[0, 1, 2, 3].map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Serves
                  <input
                    type="number"
                    min="1"
                    value={form.serves_persons ?? 1}
                    onChange={(e) => set("serves_persons", +e.target.value)}
                  />
                </label>
                <label>
                  Prep minutes
                  <input
                    type="number"
                    min="0"
                    value={form.prep_time_minutes ?? 20}
                    onChange={(e) => set("prep_time_minutes", +e.target.value)}
                  />
                </label>
              </div>
              {["is_vegetarian", "is_featured", "is_active"].map((k) => (
                <label className="check-label" key={k}>
                  <input
                    type="checkbox"
                    checked={form[k] ?? k === "is_active"}
                    onChange={(e) => set(k, e.target.checked)}
                  />
                  {label(k.replace("is_", ""))}
                </label>
              ))}
            </fieldset>
            <div className="button-row">
              {item.id && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    close();
                    navigate("/pairings?dish=" + item.id);
                  }}
                >
                  Edit pairings
                </Button>
              )}
              {editable && <Button>Save dish</Button>}
              {item.id && editable && (
                <Button
                  type="button"
                  variant="danger"
                  onClick={() => setDeleteOpen(true)}
                >
                  <Trash2 size={16} /> Remove
                </Button>
              )}
            </div>
          </form>
        )}
      </Modal>
      <Modal
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Remove dish?"
        description="The dish will be deactivated. Existing orders remain available."
      >
        <Button
          variant="danger"
          onClick={() =>
            action.mutate(
              { path: "/menu/" + item?.id, method: "DELETE" },
              {
                onSuccess: () => {
                  setDeleteOpen(false);
                  close();
                },
              },
            )
          }
        >
          Deactivate dish
        </Button>
      </Modal>
    </>
  );
}
export function Pairings({ branch, user }: PageProps) {
  const data = useData<Row>("/menu");
  const [params] = useSearchParams();
  const [selected, setSelected] = useState(params.get("dish") ?? "");
  const [search, setSearch] = useState("");
  const action = useAction();
  const items: Row[] = data.data?.items ?? [],
    pairs: Row[] = data.data?.pairings ?? [];
  const source = +selected;
  const current = pairs.filter((p) => p.menu_item_id === source);
  return (
    <>
      <PageHead
        title="Pairings"
        subtitle="Choose the suggestions guests see alongside each dish."
      />
      <Panel title="Dish pairings">
        <div className="panel-pad">
          <label>
            Dish
            <select
              value={selected}
              onChange={(e) => setSelected(e.target.value)}
            >
              <option value="">Select a dish</option>
              {items.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </select>
          </label>
          {source > 0 && (
            <>
              <div className="search-field">
                <Search size={16} />
                <input
                  placeholder="Find a side or drink"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <div className="pair-list">
                {items
                  .filter(
                    (i) =>
                      i.id !== source &&
                      i.name.toLowerCase().includes(search.toLowerCase()),
                  )
                  .map((i) => {
                    const pair = current.find((p) => p.paired_item_id === i.id);
                    return (
                      <div className="list-row" key={i.id}>
                        <span>{i.name}</span>
                        <Badge>{label(i.course ?? "")}</Badge>
                        <Button
                          variant="outline"
                          disabled={user.branch_id !== null}
                          onClick={() =>
                            action.mutate(
                              pair
                                ? {
                                    path: "/pairings/" + pair.id,
                                    method: "DELETE",
                                  }
                                : {
                                    path: "/pairings",
                                    method: "POST",
                                    data: {
                                      menu_item_id: source,
                                      paired_item_id: i.id,
                                      priority: current.length,
                                    },
                                  },
                            )
                          }
                        >
                          {pair ? (
                            <>
                              <Check size={15} /> Selected
                            </>
                          ) : (
                            "Add"
                          )}
                        </Button>
                      </div>
                    );
                  })}
              </div>
            </>
          )}
        </div>
      </Panel>
    </>
  );
}
