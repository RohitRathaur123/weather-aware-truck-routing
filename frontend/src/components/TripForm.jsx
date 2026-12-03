import PlaceInput from "./PlaceInput.jsx";

const EXAMPLES = [
  {
    name: "Dallas → Denver",
    origin: { label: "Dallas, Texas, US", lat: 32.7767, lon: -96.797 },
    destination: { label: "Denver, Colorado, US", lat: 39.7392, lon: -104.9903 },
  },
  {
    name: "Chicago → Minneapolis",
    origin: { label: "Chicago, Illinois, US", lat: 41.8781, lon: -87.6298 },
    destination: { label: "Minneapolis, Minnesota, US", lat: 44.9778, lon: -93.265 },
  },
  {
    name: "Salt Lake City → Seattle",
    origin: { label: "Salt Lake City, Utah, US", lat: 40.7608, lon: -111.891 },
    destination: { label: "Seattle, Washington, US", lat: 47.6062, lon: -122.3321 },
  },
];

const INTERVALS = [10, 25, 50];

export default function TripForm({ form, setForm, onSubmit, loading }) {
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));
  const ready = form.origin && form.destination && form.departure && form.load > 0;

  return (
    <form
      className="trip-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) onSubmit();
      }}
    >
      <PlaceInput label="Origin" value={form.origin} onChange={set("origin")} placeholder="City or address" />
      <PlaceInput label="Destination" value={form.destination} onChange={set("destination")} placeholder="City or address" />

      <div className="row">
        <label className="field">
          <span>Departure</span>
          <input type="datetime-local" value={form.departure} onChange={(e) => set("departure")(e.target.value)} required />
        </label>
        <label className="field">
          <span>Load weight</span>
          <div className="suffix-input">
            <input
              type="number"
              min="1000"
              max="100000"
              step="500"
              value={form.load}
              onChange={(e) => set("load")(Number(e.target.value))}
              required
            />
            <em>lb</em>
          </div>
        </label>
      </div>

      <div className="field">
        <span>Check weather every</span>
        <div className="segmented" role="radiogroup" aria-label="Checkpoint interval">
          {INTERVALS.map((mi) => (
            <button
              key={mi}
              type="button"
              role="radio"
              aria-checked={form.interval === mi}
              className={form.interval === mi ? "on" : ""}
              onClick={() => set("interval")(mi)}
            >
              {mi} mi
            </button>
          ))}
        </div>
      </div>

      <button className="primary" disabled={!ready || loading}>
        {loading ? <><span className="spinner small" /> Checking routes and weather…</> : "Find the safest route"}
      </button>

      <div className="examples">
        <span>Try:</span>
        {EXAMPLES.map((ex) => (
          <button
            type="button"
            key={ex.name}
            className="link"
            onClick={() => setForm((f) => ({ ...f, origin: ex.origin, destination: ex.destination }))}
          >
            {ex.name}
          </button>
        ))}
      </div>
    </form>
  );
}
