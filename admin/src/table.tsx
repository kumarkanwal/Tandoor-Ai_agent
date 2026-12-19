import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import { useState } from "react";
import { ArrowUpDown } from "lucide-react";
import { Empty } from "./ui";
import type { Row } from "./api";
export function DataTable({
  rows,
  columns,
  onRow,
}: {
  rows: Row[];
  columns: {
    key: string;
    title: string;
    render?: (r: Row) => React.ReactNode;
  }[];
  onRow?: (r: Row) => void;
}) {
  const [sorting, setSorting] = useState<SortingState>([]);
  const defs: ColumnDef<Row>[] = columns.map((c) => ({
    accessorKey: c.key,
    header: c.title,
    cell: (ctx) =>
      c.render ? c.render(ctx.row.original) : String(ctx.getValue() ?? "—"),
  }));
  const table = useReactTable({
    data: rows,
    columns: defs,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });
  if (!rows.length) return <Empty />;
  return (
    <div className="table-scroll">
      <table>
        <thead>
          {table.getHeaderGroups().map((g) => (
            <tr key={g.id}>
              {g.headers.map((h) => (
                <th key={h.id}>
                  <button onClick={h.column.getToggleSortingHandler()}>
                    {flexRender(h.column.columnDef.header, h.getContext())}
                    <ArrowUpDown size={12} />
                  </button>
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((r) => (
            <tr
              key={r.id}
              className={onRow ? "clickable" : ""}
              onClick={() => onRow?.(r.original)}
            >
              {r.getVisibleCells().map((c) => (
                <td key={c.id}>
                  {flexRender(c.column.columnDef.cell, c.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
