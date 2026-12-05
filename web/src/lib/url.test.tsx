import { render, screen } from "@testing-library/react";
import { safeHttpUrl } from "./url";
import { ExternalLink, ItemPhoto } from "../components/ItemPhoto";

describe("safeHttpUrl", () => {
  test.each([
    ["https://www.vinted.fr/items/11097245802-veste", "https://www.vinted.fr/items/11097245802-veste"],
    ["http://images1.vinted.net/t/abc.jpg", "http://images1.vinted.net/t/abc.jpg"],
    ["  https://www.vinted.fr/items/1  ", "https://www.vinted.fr/items/1"],
  ])("garde %s", (raw, expected) => {
    expect(safeHttpUrl(raw)).toBe(expected);
  });

  test.each([
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "ftp://example.com/x",
    "//evil.example/x",
    "/items/1",
    "items/1",
    "",
    "   ",
  ])("refuse %s", (raw) => {
    expect(safeHttpUrl(raw)).toBeNull();
  });

  test("refuse ce qui n'est pas une chaîne", () => {
    expect(safeHttpUrl(null)).toBeNull();
    expect(safeHttpUrl(undefined)).toBeNull();
    expect(safeHttpUrl(42)).toBeNull();
    expect(safeHttpUrl({ href: "https://x" })).toBeNull();
  });
});

describe("liens et photos d'annonces", () => {
  test("lien http(s) : nouvel onglet, noopener noreferrer", () => {
    render(<ExternalLink href="https://www.vinted.fr/items/1">Voir</ExternalLink>);
    const a = screen.getByRole("link", { name: "Voir" });
    expect(a).toHaveAttribute("href", "https://www.vinted.fr/items/1");
    expect(a).toHaveAttribute("target", "_blank");
    expect(a).toHaveAttribute("rel", "noopener noreferrer");
  });

  test("lien javascript: rendu sans href", () => {
    render(<ExternalLink href="javascript:alert(1)">Piège</ExternalLink>);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("Piège").closest("a")).toBeNull();
  });

  test("photo data: refusée, remplacée par un repli", () => {
    render(<ItemPhoto src="data:image/svg+xml,<svg onload=alert(1)>" alt="Veste" />);
    expect(screen.queryByRole("img", { name: "Veste" })).toBeNull();
    expect(screen.getByRole("img", { name: "Veste (photo indisponible)" })).toBeInTheDocument();
  });
});
