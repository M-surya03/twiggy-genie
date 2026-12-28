import { useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";
import Sidebar from "./Sidebar";
import TopBar from "./TopBar";

export default function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("twiggy-sidebar-collapsed") === "true");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButton = useRef(null);
  const drawerCloseButton = useRef(null);

  useEffect(() => {
    localStorage.setItem("twiggy-sidebar-collapsed", String(collapsed));
  }, [collapsed]);

  useEffect(() => {
    if (drawerOpen) requestAnimationFrame(() => drawerCloseButton.current?.focus());
  }, [drawerOpen]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        if (window.innerWidth >= 1024) setCollapsed((value) => !value);
      }
      if (event.key === "Escape" && drawerOpen) closeDrawer();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const closeDrawer = () => {
    setDrawerOpen(false);
    requestAnimationFrame(() => menuButton.current?.focus());
  };

  return (
    <div className={`app-shell ${collapsed ? "is-collapsed" : ""}`}>
      <Sidebar
        collapsed={collapsed}
        drawerOpen={drawerOpen}
        onCollapse={() => setCollapsed((value) => !value)}
        onClose={() => drawerOpen && closeDrawer()}
        closeRef={drawerCloseButton}
      />
      <div className="app-shell__body">
        <TopBar menuRef={menuButton} onMenu={() => setDrawerOpen(true)} />
        <Outlet />
      </div>
    </div>
  );
}
