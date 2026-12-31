import { lazy, Suspense, useState, useEffect, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  useLocation,
  NavLink,
  Routes,
  Route,
  Navigate,
} from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  ArrowRight,
  Bell,
  Eye,
  EyeOff,
  Globe2,
  Inbox,
  Landmark,
  LogOut,
  Plus,
  ShieldCheck,
  ChartColumn,
  BookOpen,
  MessageCircle,
  ClipboardCheck,
  LockKeyhole,
  ListChecks,
} from "lucide-react";
import {
  type Actor,
  type Notice,
  auth,
  cache,
  Refused,
  useData,
} from "./services/api";
import { Button } from "./components/ui/button";
import City from "./components/City";
const Intake = lazy(() => import("./pages/Intake"));
const Chat = lazy(() => import("./pages/Chat"));
import { Queue, CaseView, InboxPage, Reviews } from "./pages/Cases";
import { MyTasks } from "./components/Tasks";
const Admin = lazy(() => import("./pages/Admin"));
const Policies = lazy(() => import("./pages/Policies"));
const Privacy = lazy(() => import("./pages/Privacy"));
import "./i18n";
import "@fontsource-variable/manrope";
import "leaflet/dist/leaflet.css";
import "./style.css";
import "./portal.css";
import { short } from "./services/format";
import { forget } from "./services/pending";
import { ErrorState, Skeleton } from "./components/Shared";

function Brand() {
  return (
    <div className="brand">
      <span>
        <Landmark size={25} />
      </span>
      CivicAI
    </div>
  );
}
function Locale() {
  const { t, i18n } = useTranslation();
  return (
    <label className="locale">
      <Globe2 size={17} />
      <select
        aria-label={t("Language")}
        title={t("Language")}
        value={i18n.language}
        onChange={(e) => i18n.changeLanguage(e.target.value)}
      >
        <option value="en">English</option>
        <option value="hi">हिन्दी</option>
        <option value="mr">मराठी</option>
      </select>
    </label>
  );
}
function Login() {
  const { t } = useTranslation();
  const [register, setRegister] = useState(false),
    [busy, setBusy] = useState(false),
    [show, toggle] = useState(false),
    [message, setMessage] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!auth) {
      setMessage("Connect Supabase in frontend/.env to activate sign-in.");
      return;
    }
    const data = new FormData(e.currentTarget);
    const input = {
      email: String(data.get("email")),
      password: String(data.get("password")),
    };
    setBusy(true);
    try {
      const r = register
        ? await auth.signUp(input)
        : await auth.signInWithPassword(input);
      setMessage(
        r.error?.message ||
          (register ? "Check your email to confirm your account." : ""),
      );
    } catch {
      setMessage("Unable to reach authentication service.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <section className="poster">
        <Brand />
        <div className="headline">
          <h1>
            {t("Your voice,")}
            <br />
            <em>{t("your city.")}</em>
          </h1>
          <p>
            {t("Report local issues and follow every step toward resolution.")}
          </p>
        </div>
        <City />
      </section>
      <section className="signin">
        <Locale />
        <form onSubmit={submit}>
          <div className="seal">
            <LockKeyhole size={23} />
          </div>
          <h2>{t(register ? "Create account" : "Welcome back")}</h2>
          <p>
            {register
              ? t("Synthetic demo only. Do not enter personal information.")
              : t("Sign in to your CivicAI account.")}
          </p>
          <label>
            {t("Email address")}
            <input
              required
              name="email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
            />
          </label>
          <label>
            {t("Password")}
            <span className="password">
              <input
                required
                minLength={8}
                name="password"
                type={show ? "text" : "password"}
                autoComplete={register ? "new-password" : "current-password"}
                placeholder="••••••••"
              />
              <button
                type="button"
                aria-label={t("Toggle password")}
                onClick={() => toggle(!show)}
              >
                {show ? <EyeOff /> : <Eye />}
              </button>
            </span>
          </label>
          {message && <p role="alert">{t(message)}</p>}
          <Button className="w-full" disabled={busy}>
            {busy ? t("Loading…") : t(register ? "Create account" : "Sign in")}{" "}
            <ArrowRight size={18} />
          </Button>
          <div className="switch">
            {t(register ? "Already registered?" : "New here?")}{" "}
            <button
              type="button"
              onClick={() => {
                setRegister(!register);
                setMessage("");
              }}
            >
              {t(register ? "Sign in" : "Create account")}
            </button>
          </div>
        </form>
        <small>
          <ShieldCheck size={16} />{" "}
          {t("Synthetic demo only. Do not enter personal information.")}
        </small>
      </section>
    </main>
  );
}
function Portal({ uid, email }: { uid: string; email?: string }) {
  const location = useLocation();
  const user = useData<Actor>("me"),
    inbox = useData<Notice[]>("notifications", !!user.data);
  const { t } = useTranslation();
  const me = user.data;
  if (!me && !user.error) return <Skeleton />;
  const leave = () => {
    forget(uid);
    void auth?.signOut();
  };
  // A lost connection must not close a page that holds an unsent report.
  if (!me || user.error instanceof Refused)
    return (
      <div className="panel">
        <ErrorState retry={user.refetch} />
        <Button onClick={leave}>{t("Sign out")}</Button>
      </div>
    );
  const citizen = me.role === "citizen",
    unread = inbox.data?.[0]?.unread || 0;
  return (
    <div className="portal">
      <header>
        <Brand />
        <Locale />
        <div className="account">
          <strong>{t(me.role)}</strong>
          <span>{email || (!citizen && short(me.uid))}</span>
        </div>
        <button className="flex gap-2 items-center" onClick={leave}>
          <LogOut size={17} />
          {t("Sign out")}
        </button>
      </header>
      <div className="shell">
        <nav>
          <strong>{t("Workspace")}</strong>
          <NavLink
            to="/"
            end
            className={({ isActive }) =>
              isActive || location.pathname.startsWith("/case/") ? "active" : ""
            }
          >
            <Inbox />
            {t(citizen ? "My reports" : "Work queue")}
          </NavLink>
          {citizen && (
            <>
              <NavLink to="/chat">
                <MessageCircle />
                {t("Chat")}
              </NavLink>
              <NavLink to="/new">
                <Plus />
                {t("New report")}
              </NavLink>
            </>
          )}
          {!citizen && (
            <NavLink to="/tasks">
              <ListChecks />
              {t("My tasks")}
            </NavLink>
          )}
          {me.role === "reviewer" && (
            <NavLink to="/reviews">
              <ClipboardCheck />
              {t("Reviews")}
            </NavLink>
          )}
          {me.role === "admin" && (
            <>
              <NavLink to="/admin">
                <ChartColumn />
                {t("Administration")}
              </NavLink>
              <NavLink to="/policies">
                <BookOpen />
                {t("Live policies")}
              </NavLink>
            </>
          )}
          <NavLink to="/privacy">
            <ShieldCheck />
            {t("My data & privacy")}
          </NavLink>
          <NavLink
            to="/notifications"
            state={{ fromPortal: location.pathname !== "/notifications" }}
          >
            <span className="bell">
              <Bell />
              {unread > 0 && <b>{unread}</b>}
            </span>
            {t("Notifications")}
          </NavLink>
        </nav>
        <main>
          <Suspense fallback={<Skeleton />}>
            <Routes>
              <Route path="/" element={<Queue me={me} />} />
              <Route path="/case/:id" element={<CaseView me={me} />} />
              <Route path="/notifications" element={<InboxPage />} />
              {citizen && <Route path="/new" element={<Intake uid={uid} />} />}
              {citizen && <Route path="/chat" element={<Chat />} />}
              {!citizen && <Route path="/tasks" element={<MyTasks />} />}
              {me.role === "reviewer" && (
                <Route path="/reviews" element={<Reviews />} />
              )}
              {me.role === "admin" && (
                <>
                  <Route path="/admin" element={<Admin />} />
                  <Route path="/policies" element={<Policies />} />
                </>
              )}
              <Route path="/privacy" element={<Privacy me={me} />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </Suspense>
          <footer>
            {t("Synthetic demo only. Do not enter personal information.")}
          </footer>
        </main>
      </div>
    </div>
  );
}
function App() {
  const [email, account] = useState<string>();
  const [uid, set] = useState<string | null | undefined>(
    auth ? undefined : null,
  );
  useEffect(() => {
    let current: string | undefined;
    const sub = auth?.onAuthStateChange((_, session) => {
      if (current !== session?.user.id) cache.clear();
      current = session?.user.id;
      account(session?.user.email);
      set(current || null);
    });
    return () => sub?.data.subscription.unsubscribe();
  }, []);
  return uid === undefined ? null : uid ? (
    <Portal key={uid} uid={uid} email={email} />
  ) : (
    <Login />
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);
