import { createContext, useContext, useEffect, useState } from "react";
import { setAuthToken } from "../lib/api";

const SessionContext = createContext(null);

export function SessionProvider({ children }) {
  const [token, setToken] = useState(null);
  const [user, setUser] = useState(null);

  const signIn = (nextToken, nextUser) => {
    setAuthToken(nextToken);
    setToken(nextToken);
    setUser(nextUser || null);
  };
  const signOut = () => {
    setAuthToken(null);
    setToken(null);
    setUser(null);
  };
  const updateUser = (nextUser) => setUser((currentUser) => ({ ...currentUser, ...nextUser }));

  useEffect(() => {
    const unauthorized = () => signOut();
    window.addEventListener("twiggy:unauthorized", unauthorized);
    return () => window.removeEventListener("twiggy:unauthorized", unauthorized);
  }, []);

  return (
    <SessionContext.Provider value={{ token, user, signIn, signOut, updateUser }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  return useContext(SessionContext);
}
