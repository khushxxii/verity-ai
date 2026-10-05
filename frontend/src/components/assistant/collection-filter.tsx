"use client";

import { Check, Library } from "lucide-react";
import { DropdownMenu } from "radix-ui";

import { Button } from "@/components/ui/button";
import { Menu, MenuLabel } from "@/components/ui/menu";
import type { Collection } from "@/lib/types";

interface CollectionFilterProps {
  collections: Collection[];
  selected: string[];
  onChange: (ids: string[]) => void;
}

/** Limits a question to some collections. Nothing chosen means everything the person can read. */
export function CollectionFilter({ collections, selected, onChange }: CollectionFilterProps) {
  const chosen = collections.filter((collection) => selected.includes(collection.id));
  const label =
    chosen.length === 0
      ? "All collections"
      : chosen.length === 1
        ? chosen[0]?.name
        : `${chosen.length} collections`;
  return (
    <Menu
      align="start"
      side="top"
      trigger={
        <Button variant="ghost" size="small">
          <Library aria-hidden />
          <span className="max-w-40 truncate">{label}</span>
        </Button>
      }
    >
      <MenuLabel>Search in</MenuLabel>
      {collections.map((collection) => (
        <DropdownMenu.CheckboxItem
          key={collection.id}
          checked={selected.includes(collection.id)}
          onCheckedChange={(checked) =>
            onChange(
              checked
                ? [...selected, collection.id]
                : selected.filter((id) => id !== collection.id),
            )
          }
          // Keeps the menu open, so several can be chosen in one go.
          onSelect={(event) => event.preventDefault()}
          className="flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm outline-none select-none data-highlighted:bg-sunken"
        >
          <span className="grid size-4 place-items-center rounded border border-line-strong">
            <DropdownMenu.ItemIndicator>
              <Check className="size-3" />
            </DropdownMenu.ItemIndicator>
          </span>
          {collection.name}
        </DropdownMenu.CheckboxItem>
      ))}
    </Menu>
  );
}
