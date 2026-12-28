import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import DishRow from "./DishRow";

describe("DishRow", () => {
  it("renders only server-provided dish fields", () => {
    render(<DishRow result={{dish:{id:"D0001",name:"Server dish",veg_type:"veg",price:240},restaurant:{name:"Server restaurant"},eta_minutes:18}} />);
    expect(screen.getByText("Server dish")).toBeTruthy();
    expect(screen.getByText("Server restaurant")).toBeTruthy();
    expect(screen.getByText("₹240")).toBeTruthy();
    expect(screen.getByText("18 min")).toBeTruthy();
  });
});
