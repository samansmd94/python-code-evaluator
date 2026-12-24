import { useEffect, useRef, useState } from "react";
import {
  Activity,
  BookOpenCheck,
  ChevronRight,
  Code2,
  Braces,
  LayoutDashboard,
  Menu,
  Info,
  X,
} from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

const navigation = [
  { label: "Dashboard", to: "/", icon: LayoutDashboard, end: true },
  { label: "Exercises", to: "/exercises", icon: BookOpenCheck },
  { label: "Custom Evaluator", to: "/custom-evaluator", icon: Braces },
  { label: "Evaluation History", to: "/history", icon: Activity },
  { label: "About", to: "/about", icon: Info },
];

function currentSection(pathname: string): string {
  if (pathname.startsWith("/exercises")) return "Exercises";
  if (pathname.startsWith("/custom-evaluator")) return "Custom Evaluator";
  if (pathname.startsWith("/history")) return "Evaluation History";
  if (pathname.startsWith("/settings") || pathname.startsWith("/about")) return "About";
  return "Dashboard";
}

export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(max-width: 680px)").matches,
  );
  const triggerRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const firstLinkRef = useRef<HTMLAnchorElement>(null);
  const wasMenuOpen = useRef(false);
  const location = useLocation();
  const section = currentSection(location.pathname);

  useEffect(() => {
    const query = window.matchMedia("(max-width: 680px)");
    const handleChange = (event: MediaQueryListEvent) => {
      setIsMobile(event.matches);
      setMenuOpen(false);
      if (event.matches && sidebarRef.current?.contains(document.activeElement)) {
        triggerRef.current?.focus();
      } else if (!event.matches && document.activeElement === triggerRef.current) {
        firstLinkRef.current?.focus();
      }
    };
    setIsMobile(query.matches);
    query.addEventListener("change", handleChange);
    return () => query.removeEventListener("change", handleChange);
  }, []);

  useEffect(() => {
    if (isMobile && menuOpen) firstLinkRef.current?.focus();
    else if (isMobile && wasMenuOpen.current) triggerRef.current?.focus();
    wasMenuOpen.current = menuOpen;
  }, [isMobile, menuOpen]);

  useEffect(() => {
    if (!isMobile || !menuOpen) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
      } else if (event.key === "Tab" && sidebarRef.current) {
        const focusable = sidebarRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled])',
        );
        const first = focusable.item(0);
        const last = focusable.item(focusable.length - 1);
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isMobile, menuOpen]);

  function closeMobileMenu() {
    setMenuOpen(false);
    if (isMobile) triggerRef.current?.focus();
  }

  return (
    <div className="app-frame">
      {menuOpen ? (
        <div className="mobile-scrim" aria-hidden="true" onClick={closeMobileMenu} />
      ) : null}
      <aside
        ref={sidebarRef}
        id="app-sidebar"
        className={`sidebar ${menuOpen ? "sidebar-open" : ""}`}
        role={isMobile && menuOpen ? "dialog" : undefined}
        aria-label={isMobile && menuOpen ? "Mobile navigation" : undefined}
        aria-modal={isMobile && menuOpen ? true : undefined}
        aria-hidden={isMobile && !menuOpen}
        inert={isMobile && !menuOpen}
      >
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true">
            <Code2 size={19} strokeWidth={2.5} />
          </div>
          <div>
            <p className="brand-title">Code Evaluator</p>
            <p className="brand-caption">Python workspace</p>
          </div>
          <button
            className="sidebar-close"
            aria-label="Close menu"
            onClick={closeMobileMenu}
          >
            <X size={19} />
          </button>
        </div>

        <div className="nav-section-label">Workspace</div>
        <nav className="side-nav" aria-label="Main navigation">
          {navigation.map(({ label, to, icon: Icon, end }) => (
            <NavLink
              key={to}
              ref={to === "/" ? firstLinkRef : undefined}
              to={to}
              end={end}
              onClick={() => setMenuOpen(false)}
              className={({ isActive }) =>
                `nav-link ${isActive ? "nav-link-active" : ""}`
              }
            >
              <Icon size={18} strokeWidth={1.9} />
              <span>{label}</span>
              <ChevronRight className="nav-chevron" size={15} />
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div>
            <p className="sidebar-status-title">Python Code Evaluator</p>
            <p className="sidebar-status-caption">Local workspace</p>
          </div>
        </div>
      </aside>

      <div className="main-column" inert={isMobile && menuOpen}>
        <header className="topbar">
          <button
            className="mobile-menu-button"
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            aria-expanded={isMobile && menuOpen}
            aria-controls="app-sidebar"
            ref={triggerRef}
            onClick={() => setMenuOpen(true)}
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumbs" aria-label="Breadcrumb">
            <span>Workspace</span>
            <ChevronRight size={14} />
            <strong>{section}</strong>
          </div>
          <div className="topbar-meta">Local workspace</div>
        </header>
        <main className="page-content" key={location.pathname}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
