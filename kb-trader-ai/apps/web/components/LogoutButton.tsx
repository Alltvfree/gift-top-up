"use client";
import { LogOut } from "lucide-react";

export default function LogoutButton() {
  async function out() {
    await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    window.location.href = "/login";
  }
  return <button onClick={out} className="ghost" aria-label="Sign out"><LogOut size={14} /> Sign out</button>;
}
