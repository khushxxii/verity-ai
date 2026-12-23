import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { navigation } from "@/test/navigation";
import { renderApp } from "@/test/render";
import { apiError, stubServer } from "@/test/server";

import { CreateOrganisation } from "./create-organisation";
import { LoginForm } from "./login-form";
import { RegisterForm } from "./register-form";
import { SignIn } from "./sign-in";

const PASSWORD = "correct horse battery";

describe("signing in", () => {
  async function signIn(next?: string) {
    const { user } = renderApp(<LoginForm next={next} />);
    await user.type(screen.getByLabelText("Work email"), "avery@example.com");
    await user.type(screen.getByLabelText("Password"), PASSWORD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
  }

  it("sends the credentials and opens the dashboard", async () => {
    const requests = stubServer({ "POST /auth/login": {} });
    await signIn();
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/dashboard"));
    expect(requests).toEqual([
      { route: "POST /auth/login", body: { email: "avery@example.com", password: PASSWORD } },
    ]);
  });

  it("returns to the page that asked for the sign-in", async () => {
    stubServer({ "POST /auth/login": {} });
    await signIn("/documents/7");
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/documents/7"));
  });

  it.each(["https://evil.example", "//evil.example", "/\\evil.example"])(
    "does not follow %s",
    async (next) => {
      stubServer({ "POST /auth/login": {} });
      await signIn(next);
      await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/dashboard"));
    },
  );

  it("shows why it failed and stays on the page", async () => {
    stubServer({
      "POST /auth/login": () => apiError(401, "bad_credentials", "Wrong email or password."),
    });
    await signIn();
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
    expect(navigation.router.replace).not.toHaveBeenCalled();
  });
});

describe("registering", () => {
  it("creates the account, then continues with the organisation", async () => {
    const requests = stubServer({ "POST /auth/register": {}, "POST /organisations": {} });
    const { user, rerender } = renderApp(<RegisterForm />);
    await user.type(screen.getByLabelText("Full name"), "Avery Collins");
    await user.type(screen.getByLabelText("Work email"), "avery@example.com");
    await user.type(screen.getByLabelText("Password"), PASSWORD);
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/onboarding"));

    rerender(<CreateOrganisation />);
    await user.type(screen.getByLabelText("Organisation name"), "Halden");
    await user.click(screen.getByRole("button", { name: "Create organisation" }));
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/dashboard"));
    expect(requests.at(-1)?.body).toEqual({ name: "Halden" });
  });

  it("shows a problem next to its field", async () => {
    stubServer({
      "POST /auth/register": () =>
        apiError(422, "invalid_input", "Check the form.", { fields: { password: "Too common." } }),
    });
    const { user } = renderApp(
      <RegisterForm invitation={{ token: "t", email: "sam@example.com" }} />,
    );
    expect(screen.getByLabelText("Work email")).toBeDisabled();
    await user.type(screen.getByLabelText("Full name"), "Sam");
    await user.type(screen.getByLabelText("Password"), PASSWORD);
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Too common.")).toBeVisible();
  });
});

describe("the public demo", () => {
  it("opens a workspace without an account", async () => {
    const requests = stubServer({
      "GET /auth/options": { demo: true, registration: false },
      "POST /auth/demo": {},
    });
    const { user } = renderApp(<SignIn />);
    await user.click(await screen.findByRole("button", { name: "Open the demo" }));
    await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/dashboard"));
    expect(requests.at(-1)?.route).toBe("POST /auth/demo");
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  });

  it("says when the demo is full", async () => {
    stubServer({
      "GET /auth/options": { demo: true, registration: false },
      "POST /auth/demo": () => apiError(429, "demo_limit", "Come back tomorrow."),
    });
    const { user } = renderApp(<SignIn />);
    await user.click(await screen.findByRole("button", { name: "Open the demo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Come back tomorrow.");
  });

  it("is absent from a normal installation", async () => {
    stubServer({ "GET /auth/options": { demo: false, registration: true } });
    renderApp(<SignIn />);
    expect(await screen.findByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Create an account" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open the demo" })).not.toBeInTheDocument();
  });
});
