import { notFound } from "next/navigation";

/** Any address without a page gets the site's own "not found", with its menu and search. */
export default function Missing() {
  notFound();
}
