"use client";

import Link from "next/link";
import { useState } from "react";
import { EntryForm, MemberOnly } from "@/components/profiles/MyProfile";

/** One form: where it is published, and a few words about it. */
export function Share() {
  const [added, setAdded] = useState(0);
  return (
    <MemberOnly why="Sign in first, so your links show on a page of your own and only you can change them.">
      {added > 0 && (
        <p className="s-note" role="status">
          Added. It is on <Link href="/profile" className="s-link">your page</Link> and in{" "}
          <Link href="/published" className="s-link">what people published</Link>. Add another below if you like.
        </p>
      )}
      <EntryForm done={() => setAdded((n) => n + 1)} />
    </MemberOnly>
  );
}
