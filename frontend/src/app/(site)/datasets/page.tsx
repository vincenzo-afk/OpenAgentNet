import { redirect } from "next/navigation";

/** The dataset directory is the catalogue's datasets category, which has dataset-specific filters. */
export default function DatasetsPage() {
  redirect("/explore/datasets");
}
