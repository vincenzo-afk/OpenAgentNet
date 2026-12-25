"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { FollowButton } from "@/components/intel/Tracking";
import { followable } from "@/lib/watch";

function Button() {
  const address = followable(usePathname(), useSearchParams().toString());
  if (!address) return null;
  return (
    <p className="s-followlist">
      <FollowButton kind="search" value={address} label="Tell me when there is more like this" />
    </p>
  );
}

/** Follow exactly what is on the page: the words typed and the filters chosen. Nothing when neither is set. */
export const FollowList = () => (
  <Suspense fallback={null}>
    <Button />
  </Suspense>
);
