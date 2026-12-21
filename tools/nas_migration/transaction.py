"""Resumable NAS cutover. Persist intent before each potentially disruptive step."""


def migrate(host, action, progress):
    with host.lock():
        entry = host.load()
        stage = entry.get("stage")
        if stage in ("active", "retired") and action == "check":
            host.verify(stage == "active")
            return entry
        if not stage:
            progress("inspect")
            entry = host.inspect()
            if action == "check":
                return dict(entry, stage="initial")
            if action != "prepare" or entry != host.review:
                host.fail("changed")
            host.save(entry, "parking")
            try:
                progress("parking")
                host.park(False)
                progress("permissions")
                host.workspace()
                result = host.worker("prepare", progress)
                if result["stats"] != entry["stats"]:
                    host.fail("changed")
                host.save(entry, "switching")
                progress("switching")
                host.mount(True, entry)
                host.worker("activate", progress)
                host.save(entry, "starting")
                progress("starting")
                host.start(True)
                progress("health")
                host.verify(True)
                host.save(entry, "active")
                return entry
            except Exception:
                # Lost replies may have been committed. Re-read the durable
                # decision before compensating, including on a new connection.
                entry = host.load()
                if entry.get("stage") == "active":
                    return entry
                if not entry.get("stage"):
                    host.fail("recovery")
        elif stage in ("active", "retired") and (action != "rollback" or stage != "active"):
            host.fail("changed")

        progress("recover")
        stage = entry["stage"]
        try:
            if stage in ("active", "starting", "stopping"):
                host.save(entry, "stopping")
                host.park(True)
                # Do not move the mount back until post-start writes are excluded.
                if host.worker("check", progress)["stage"] != "active":
                    host.fail("changed")
                host.save(entry, "restoring")
            if entry["stage"] in ("switching", "restoring"):
                host.mount(False, entry)
                current = host.worker("check", progress)["stage"]
                if current != "retired":
                    host.worker("rollback", progress)
                host.save(entry, "restarting")
            if entry["stage"] not in ("parking", "restarting"):
                host.fail("recovery")
            host.start(False)
            host.verify(False)
            host.save(entry, "retired")
            return entry
        except Exception:
            host.fail("recovery")
