import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../lib/api";
import { useSession } from "./session";

const CartContext = createContext(null);

export function CartProvider({ children }) {
  const { token } = useSession();
  const [cart, setCart] = useState(null);
  const [error, setError] = useState("");

  const refreshCart = useCallback(async () => {
    if (!token) return;
    setError("");
    try {
      setCart(await api("/cart"));
    } catch (requestError) {
      setError(requestError.message);
    }
  }, [token]);

  useEffect(() => {
    refreshCart();
  }, [refreshCart]);

  return (
    <CartContext.Provider value={{ cart, setCart, refreshCart, error }}>
      {children}
    </CartContext.Provider>
  );
}

export function useCart() {
  return useContext(CartContext);
}
