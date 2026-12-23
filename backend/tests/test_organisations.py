import pytest

from conftest import PASSWORD


def test_creator_becomes_admin_with_a_default_collection(admin):
    me = admin.get("/auth/me").json()
    assert me["role"] == "admin"
    assert [c["name"] for c in admin.get("/collections").json()] == ["General"]


def test_no_organisation_means_no_data(new_client):
    client = new_client().register("Solo", "solo@example.com")
    response = client.get("/documents")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "no_organisation"


def test_invited_member_joins_with_the_given_role(admin, join):
    viewer = join("Vera", "viewer")
    assert viewer.get("/auth/me").json()["role"] == "viewer"
    assert {m["user"]["name"] for m in admin.get("/members").json()} == {"Ada", "Vera"}
    assert admin.get("/invitations").json() == []


def test_invitation_works_once_and_only_for_its_email(admin, new_client):
    link = admin.post("/invitations", json={"email": "x@acme.example", "role": "editor"}).json()[
        "link"
    ]
    token = link.rsplit("/", 1)[1]
    body = {"name": "Y", "email": "y@acme.example", "password": PASSWORD}
    body["invitation_token"] = token
    assert new_client().post("/auth/register", json=body).status_code == 422
    new_client().register("X", "x@acme.example", token)
    assert new_client().post("/invitations/preview", json={"token": token}).status_code == 404


def test_existing_user_accepts_an_invitation(admin, outsider):
    invitation = {"email": "omar@globex.example", "role": "viewer"}
    token = admin.post("/invitations", json=invitation).json()["link"].rsplit("/", 1)[1]
    preview = outsider.post("/invitations/preview", json={"token": token}).json()
    assert preview["organisation_name"] == "Acme"
    assert preview["has_account"] is True
    assert outsider.post("/invitations/accept", json={"token": token}).status_code == 204
    me = outsider.get("/auth/me").json()
    assert me["organisation"]["name"] == "Acme"
    assert me["role"] == "viewer"
    assert len(me["organisations"]) == 2


def test_revoked_invitation_stops_working(admin, new_client):
    body = {"email": "x@acme.example", "role": "editor"}
    invitation = admin.post("/invitations", json=body).json()
    token = invitation["link"].rsplit("/", 1)[1]
    assert admin.delete(f"/invitations/{invitation['id']}").status_code == 204
    assert new_client().post("/invitations/preview", json={"token": token}).status_code == 404


@pytest.mark.parametrize("role", ["editor", "viewer"])
def test_only_admins_administer(admin, join, role):
    member = join("Max", role)
    general = member.collection()
    attempts = [
        member.get("/members"),
        member.patch(f"/members/{member.user_id}", json={"role": "admin"}),
        member.delete(f"/members/{admin.user_id}"),
        member.get("/invitations"),
        member.post("/invitations", json={"email": "z@z.example", "role": "admin"}),
        member.patch("/organisation", json={"name": "Mine"}),
        member.post("/collections", json={"name": "Mine"}),
        member.patch(f"/collections/{general}", json={"visibility": "restricted"}),
        member.delete(f"/collections/{general}"),
        member.get(f"/collections/{general}/grants"),
        member.put(f"/collections/{general}/grants/{member.user_id}", json={"access": "write"}),
        member.get("/analytics"),
    ]
    assert {response.status_code for response in attempts} == {403}


def test_the_last_admin_cannot_leave(admin, join):
    me = f"/members/{admin.user_id}"
    assert admin.patch(me, json={"role": "viewer"}).status_code == 409
    assert admin.delete(me).status_code == 409
    second = join("Bea", "admin")
    assert admin.patch(me, json={"role": "viewer"}).status_code == 200
    assert second.patch(f"/members/{second.user_id}", json={"role": "viewer"}).status_code == 409


def test_role_change_and_removal_apply_at_once(admin, join):
    member = join("Max", "editor")
    admin.patch(f"/members/{member.user_id}", json={"role": "viewer"})
    assert member.upload("a.txt", b"some text here").status_code == 403
    assert admin.delete(f"/members/{member.user_id}").status_code == 204
    assert member.get("/documents").status_code == 403


def test_members_of_one_organisation_are_invisible_to_another(admin, outsider):
    assert outsider.delete(f"/members/{admin.user_id}").status_code == 404
    assert outsider.post(f"/organisations/{admin.organisation_id}/switch").status_code == 404


def test_viewer_cannot_be_granted_write(admin, join):
    viewer = join("Vera", "viewer")
    url = f"/collections/{admin.collection()}/grants/{viewer.user_id}"
    assert admin.put(url, json={"access": "write"}).status_code == 422
    assert admin.put(url, json={"access": "read"}).status_code == 200


def test_collection_with_documents_cannot_be_deleted(admin):
    admin.upload("a.txt", b"Some words for a document.")
    response = admin.delete(f"/collections/{admin.collection()}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "collection_not_empty"
