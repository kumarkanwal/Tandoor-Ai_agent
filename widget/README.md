# Urban Tandoor chat widget

## Backend contract used

All paths are prefixed with `/api/v1` on `data-api-base`. Money values can be
JSON numbers or decimal strings; the widget displays them without calculating bills.

- `POST /chat/sessions` returns `session_id`, `greeting`, `quick_replies`.
- `GET /chat/sessions/{id}` returns `session_id`, `stage`, `language`,
  `branch_id`, `order_type`, `party_size`, and `cart`.
- `GET /chat/sessions/{id}/messages` returns an array of user/assistant
  `{role, content, created_at}` messages; internal events are excluded.
- `POST /chat/sessions/{id}/messages` accepts `{message}` and returns `reply`,
  `quick_replies`, `stage`, `cart`, `order`, `suggested_items`, and `tools_used`.
- Cart writes: `POST .../cart/items` accepts `{menu_code, quantity}`;
  `PATCH .../cart/items/{menu_code}` accepts `{quantity}` (0 removes);
  `DELETE .../cart/items/{menu_code}` removes. Each returns `{cart}`. A 409
  `{code:"order_details_required"}` means the guest must choose a branch and
  order type in chat first.
- Cart lines include `menu_code`, `name`, `quantity`, `line_total`, `image_url`,
  `serves_persons` and `course`. Bill contains `subtotal`, `gst_rate`, `gst_amount`,
  `delivery_fee`, `total`, `delivery_shortfall`, and `free_delivery_shortfall`.
- `GET /branches/{id}` supplies the branch name. `GET /menu` lists active menu
  items; its optional `branch` and `course` filters are server-side.
- `GET /orders/track?order_number=&phone=` requires both fields. The track button
  sends a chat message so the assistant can request the phone.

The order result has `order_number`, `status`, `total`, and `payment_method`,
but no branch or order type; those are taken from restored session state. The
history endpoint does not persist dish cards; restored history contains their
original text. Order cards can be reconstructed from the backend's deterministic
placed-order receipt. If a message times out, the widget checks persisted history
before offering a retry, reducing the chance of repeating a completed action.

In a live demo the model initially supplied `dine-in` to a backend tool that
expects `dine_in`, so it asked for the branch again. Explicitly specifying the
`dine_in` order type allowed the flow to proceed; the widget does not alter the
guest's message or the existing order-details validation.

## Development

Run the backend, then in this directory run `npm install` and `npm run dev`.
`predev` builds the widget so the demo's one-line embed can load the bundle from
the backend. `npm run build` creates `dist/urban-tandoor-widget.js`; `npm test`
runs the test suite. The backend must allow the demo origin in `ALLOWED_ORIGINS`.

```html
<script
  src="http://localhost:8000/widget/urban-tandoor-widget.js"
  data-api-base="http://localhost:8000"
  defer
></script>
```
