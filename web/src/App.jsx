import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import AppShell from "./components/AppShell";
import ChatWelcome from "./components/ChatWelcome";
import SignIn from "./pages/SignIn";
import { useSession } from "./state/session";
import Explore from "./pages/Explore";
import Orders from "./pages/Orders";
import Group from "./pages/Group";
import Preferences from "./pages/Preferences";
import NotFound from "./pages/NotFound";
import JoinGroup from "./pages/JoinGroup";
import SharedConversation from "./pages/SharedConversation";

function Protected() {
  const { token } = useSession();
  return token ? <Outlet /> : <Navigate to="/sign-in" replace />;
}

function Placeholder({ title }) {
  if (title === "Chat") return <ChatWelcome />;
  return (
    <main className="page">
      <p className="page__eyebrow">Twiggy · {title}</p>
      <h1>{title}</h1>
      <p className="page__lede">A calm, focused {title.toLowerCase()} workspace.</p>
      <div className="page__status"><span aria-hidden="true" /> Ready for the next connection</div>
    </main>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignIn />} />
      <Route path="/groups/shared/:shareCode" element={<JoinGroup />} />
      <Route path="/conversations/shared/:shareCode" element={<SharedConversation />} />
      <Route element={<Protected />}>
        <Route element={<AppShell />}>
        <Route path="/" element={<Placeholder title="Chat" />} />
        <Route path="/explore" element={<Explore />} />
        <Route path="/orders" element={<Orders />} />
        <Route path="/orders/:orderId" element={<Orders />} />
        <Route path="/group" element={<Group />} />
        <Route path="/preferences" element={<Preferences />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
