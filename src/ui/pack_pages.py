"""Pages from add-on packs (web_pages() in a pack, docs/addons.md): served under their address and everything below
it, with their link in the bar.

A page's handle(request) gets {"method", "path", "query", "form", "files", "config"} - form and query as plain
text values, files as {field: bytes} - and answers one of:
  {"html": a whole page}                  shown with the bar
  {"json": a value}                       for the page's own script
  {"download": (file name, bytes, type)}  saved by the browser
  {"redirect": "/an/address"}
with "status" for another code than 200. A page cannot take an address the server already has; a handler that
fails gives an error page naming its pack, and the server goes on."""
import html

from src import addons, utils

logger = utils.get_logger()

# taken by pages mounted after the routes are added (the Gradio pages)
_MOUNTED = ("/ui", "/diary")


def _taken(app, path: str) -> bool:
    paths = [getattr(r, "path", "") for r in app.routes] + list(_MOUNTED)
    return any(p == path or p.startswith(path + "/") or path.startswith(p + "/") for p in paths if p and p != "/")


def serve(app, config) -> list[str]:
    """Adds every pack page that can have its address; returns the addresses served."""
    from fastapi import Request
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
    from src.ui import nav

    served = []
    for page in addons.web_pages():
        path = "/" + str(page.get("path", "")).strip("/")
        handle = page.get("handle")
        if path == "/" or not callable(handle) or _taken(app, path):
            logger.warning(f"Add-on pack {page.get('pack')}: page {path} not served (no handler, or the address "
                           f"is the server's own)")
            continue

        def answer(request: Request, handle=handle, pack=page.get("pack"), home=path):
            async def run():
                form, files = {}, {}
                if request.method == "POST":
                    for name, value in (await request.form()).multi_items():
                        if hasattr(value, "read"):
                            files[name] = await value.read()
                        else:
                            form[name] = str(value)
                req = {"method": request.method, "path": request.url.path, "query": dict(request.query_params),
                       "form": form, "files": files, "config": config}
                try:
                    out = handle(req) or {}
                except Exception as e:
                    logger.warning(f"Add-on pack {pack}: page {request.url.path} failed: {e}")
                    body = (f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Error</title>"
                            f"<style>{nav.SHARED_CSS}</style></head><body><main><h1>This page failed</h1>"
                            f"<p class=\"banner wrong\">The add-on pack {html.escape(str(pack))} could not answer: "
                            f"{html.escape(str(e))}</p></main></body></html>")
                    return HTMLResponse(nav.with_nav(body, home), status_code=500)
                status = int(out.get("status", 200))
                if "json" in out:
                    return JSONResponse(out["json"], status_code=status)
                if "download" in out:
                    name, data, kind = out["download"]
                    return Response(data, media_type=kind, status_code=status,
                                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
                if "redirect" in out:
                    return RedirectResponse(out["redirect"], status_code=303)
                return HTMLResponse(nav.with_nav(str(out.get("html", "")), home), status_code=status)
            return run()

        async def endpoint(request: Request, rest: str = "", answer=answer):
            return await answer(request)

        app.add_api_route(path, endpoint, methods=["GET", "POST"], include_in_schema=False)
        app.add_api_route(path + "/{rest:path}", endpoint, methods=["GET", "POST"], include_in_schema=False)
        nav.add_page(path, str(page.get("label") or path), str(page.get("group") or "In game"))
        served.append(path)
    return served
