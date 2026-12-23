import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeCollection, makeMe } from "@/test/data";
import { navigation } from "@/test/navigation";
import { renderApp } from "@/test/render";
import { apiError, stubServer } from "@/test/server";

import { CollectionSettings } from "./collection-settings";
import { MemberSettings } from "./member-settings";
import { SettingsFrame } from "./settings-frame";

const member = (id: string, name: string, role: string) => ({
  user: { id, name, email: `${name.toLowerCase()}@example.com` },
  role,
  joined_at: "2026-01-05T10:00:00Z",
});
const MEMBERS = [member("user-1", "Avery", "admin"), member("user-2", "Sam", "viewer")];

describe("members", () => {
  it("creates an invitation and shows its link once", async () => {
    const requests = stubServer({
      "GET /members": MEMBERS,
      "GET /invitations": [],
      "POST /invitations": {
        id: "inv-1",
        email: "kim@example.com",
        role: "editor",
        expires_at: "2026-02-01T00:00:00Z",
        link: "http://localhost/invite/secret",
      },
    });
    const { user } = renderApp(<MemberSettings />, makeMe());
    await user.click(await screen.findByRole("button", { name: "Invite" }));
    await user.type(screen.getByLabelText("Email"), "kim@example.com");
    await user.click(screen.getByRole("radio", { name: /Editor/ }));
    await user.click(screen.getByRole("button", { name: "Create invitation" }));
    expect(await screen.findByLabelText("Invitation link")).toHaveValue(
      "http://localhost/invite/secret",
    );
    expect(requests).toContainEqual({
      route: "POST /invitations",
      body: { email: "kim@example.com", role: "editor" },
    });
  });

  it("keeps the dialog open with the reason when a member cannot be removed", async () => {
    stubServer({
      "GET /members": MEMBERS,
      "GET /invitations": [],
      "DELETE /members/user-1": () => apiError(409, "last_admin", "There must be one admin."),
    });
    const { user } = renderApp(<MemberSettings />, makeMe());
    await user.click(await screen.findByRole("button", { name: "Remove Avery" }));
    await user.click(screen.getByRole("button", { name: "Remove member" }));
    expect(await within(screen.getByRole("alertdialog")).findByRole("alert")).toHaveTextContent(
      "There must be one admin.",
    );
  });
});

describe("collection access", () => {
  it("lists who can be given access and saves a change", async () => {
    const requests = stubServer({
      "GET /collections": [makeCollection({ name: "Board", visibility: "restricted" })],
      "GET /collections/col-1/grants": [],
      "GET /members": MEMBERS,
      "PUT /collections/col-1/grants/user-2": null,
    });
    const { user } = renderApp(<CollectionSettings />, makeMe());
    await user.click(await screen.findByRole("button", { name: "Manage access" }));
    const access = await screen.findByLabelText("Access for Sam");
    // Admins read everything, and a viewer cannot be allowed to edit.
    expect(screen.queryByLabelText("Access for Avery")).not.toBeInTheDocument();
    expect(within(access).queryByText("Can read and edit")).not.toBeInTheDocument();
    await user.selectOptions(access, "Can read");
    expect(requests).toContainEqual({
      route: "PUT /collections/col-1/grants/user-2",
      body: { access: "read" },
    });
  });
});

it("shows only the account settings to people who are not admins", () => {
  navigation.pathname = "/settings/members";
  renderApp(<SettingsFrame>secret</SettingsFrame>, makeMe("editor"));
  expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual(["Your account"]);
  expect(screen.queryByText("secret")).not.toBeInTheDocument();
});
