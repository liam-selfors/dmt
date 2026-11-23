# AC-VINT-006

Covers: R-VINT-003
Kind: generated-test

Graph `G` as in AC-VINT-002 (names equal ids). `I` is `initialState()`; `D(n)` is `detailHtml(<node n>, G)` and `R(t)` is `resultsHtml(search(G, t), G)`, both called through the runner.

```gherkin
Given the asset run through asset_runner
When reduce(I, {type: "load", hash: "#focus=orders&hops=2&q=cust"}, G) is called
Then state is {focus: "orders", hops: 2, q: "cust", path: [], selected: "orders"} and effects are [{type: "searchText", text: "cust"}, {type: "results", html: R("cust")}, {type: "viewer", event: {type: "highlight", ids: ["customer", "line", "orders", "region"]}}, {type: "viewer", event: {type: "fit", ids: ["customer", "line", "orders", "region"]}}, {type: "detail", html: D("orders")}]

When reduce(I, {type: "load", hash: "#focus=zz"}, G) and reduce(I, {type: "load", hash: ""}, G) are called
Then both states equal I and both effect lists are []

When reduce(I, {type: "choose", id: "customer"}, G) is called
Then state is {focus: "customer", hops: 1, q: "", path: [], selected: "customer"} and effects are the highlight and fit of ["customer", "orders", "region"], detail D("customer"), and {type: "hash", value: "#focus=customer&hops=1"}

When reduce(I, {type: "search", text: "re"}, G) is called
Then state.q is "re" and effects are [{type: "results", html: R("re")}, {type: "hash", value: "#q=re"}]
And I is unchanged after every call
```
