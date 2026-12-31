import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
import type { ComponentProps } from "react";
const variants = cva(
  "inline-flex items-center justify-center gap-2 rounded-xl px-4 py-3 font-bold disabled:opacity-60 transition-colors",
  {
    variants: {
      variant: {
        default: "bg-[#086653] hover:bg-[#064d40] text-white",
        outline:
          "border border-[#cddcd6] bg-white hover:bg-emerald-50 text-[#095745]",
      },
    },
    defaultVariants: { variant: "default" },
  },
);
export function Button({
  asChild,
  variant,
  className,
  ...props
}: ComponentProps<"button"> & {
  asChild?: boolean;
  variant?: "default" | "outline";
}) {
  const Component = asChild ? Slot : "button";
  return <Component className={variants({ variant, className })} {...props} />;
}
