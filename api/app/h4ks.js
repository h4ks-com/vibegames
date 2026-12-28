window.h4ks = (() => {
  async function call(path, method = "GET", body) {
    const response = await fetch(`/__api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
    if (!response.ok) {
      const { detail } = await response.json().catch(() => ({ detail: "Try again in a moment" }));
      const message = typeof detail === "string" ? detail : "Check the id, data and options you sent";
      throw Object.assign(new Error(message), { status: response.status });
    }
    return response.json();
  }

  function collection(name) {
    const path = (id) => `/db/${encodeURIComponent(name)}/${encodeURIComponent(id)}`;
    const set = (id, data, { public: isPublic = false } = {}) => call(path(id), "PUT", { data, public: isPublic });
    return {
      set,
      add: (data, options) => set(crypto.randomUUID(), data, options),
      get: (id) =>
        call(path(id)).catch((error) => {
          if (error.status === 404) return null;
          throw error;
        }),
      list: (options = {}) => call(`/db/${encodeURIComponent(name)}?${new URLSearchParams(options)}`),
      delete: (id) => call(path(id), "DELETE"),
    };
  }

  function login() {
    const next = encodeURIComponent(location.pathname + location.search + location.hash);
    // Logto refuses to load inside a frame, so an embedded game logs in from a new tab.
    window.open(`/__auth/login?next=${next}`, window.top === window ? "_self" : "_blank");
  }

  return { user: async () => (await call("/me")).user, login, db: { collection } };
})();
