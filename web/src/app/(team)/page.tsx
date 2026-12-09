import { Suspense } from "react";
import { Board } from "@/components/Board";
import { Loading } from "@/components/ui";

export default function HomePage() {
  return (
    <Suspense fallback={<Loading />}>
      <Board />
    </Suspense>
  );
}
