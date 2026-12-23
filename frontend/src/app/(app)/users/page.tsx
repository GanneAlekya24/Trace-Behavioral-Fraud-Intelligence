import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { apiGet, requireUser } from "@/lib/api";
import { ROLE_LABEL, type User } from "@/lib/types";

export const metadata: Metadata = { title: "Users" };

export default async function UsersPage() {
  if ((await requireUser()).role !== "admin") notFound(); // the API refuses too; this is just a clearer page
  const users = await apiGet<User[]>("/api/users");
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <h1 className="text-3xl font-semibold">Users</h1>
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full text-left text-sm">
          <thead className="border-b text-muted-foreground">
            <tr>
              {["Name", "Username", "Role", "Status"].map((h) => (
                <th key={h} scope="col" className="px-4 py-3 font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {users.map((u) => (
              <tr key={u.user_id}>
                <td className="px-4 py-3 font-medium">{u.name}</td>
                <td className="px-4 py-3">{u.username}</td>
                <td className="px-4 py-3">{ROLE_LABEL[u.role]}</td>
                <td className="px-4 py-3">{u.active ? "Active" : "Deactivated"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
