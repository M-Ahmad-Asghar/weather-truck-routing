import { useEffect, useRef } from 'react'

export function AboutSheet({ onClose }: { onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      previous?.focus()
    }
  }, [onClose])

  return (
    <div className="sheet-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="sheet" role="dialog" aria-modal="true" aria-labelledby="about-title">
        <button ref={closeRef} type="button" className="link-button sheet__close" onClick={onClose}>
          Close
        </button>
        <h2 id="about-title">How routes are scored</h2>
        <p>
          TomTom returns up to three truck routes. Each route gets a weather checkpoint every 10, 25
          or 50 miles. For every checkpoint the app takes the Open-Meteo forecast for the hour the
          truck is expected there, and rates wind, rain and snow separately. The checkpoint takes the
          worst of the three.
        </p>
        <table>
          <thead>
            <tr>
              <th>Level</th>
              <th>Wind (mph)</th>
              <th>Rain (in/hr)</th>
              <th>Snow (in/hr)</th>
            </tr>
          </thead>
          <tbody>
            {[
              ['Low', '< 25', '< 0.10', '< 0.5'],
              ['Moderate', '25 – 34', '0.10 – 0.24', '0.5 – 0.9'],
              ['High', '35 – 44', '0.25 – 0.49', '1.0 – 1.9'],
              ['Severe', '45 – 54', '0.50 – 1.00', '2.0 – 3.0'],
              ['No travel', '≥ 55', '> 1.00', '> 3.0'],
            ].map(([lvl, ...cells]) => (
              <tr key={lvl}>
                <td>{lvl}</td>
                {cells.map((c, i) => (
                  <td key={i} className="mono">
                    {c}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <h3>Load rules</h3>
        <ul>
          <li>Wind 45–54 mph with more than 30,000 lb: No travel.</li>
          <li>Wind 35–44 mph with more than 40,000 lb: Severe.</li>
          <li>Wind uses the higher of sustained wind and gusts.</li>
        </ul>
        <h3>Choosing a route</h3>
        <ol>
          <li>Routes with any No-travel miles are excluded.</li>
          <li>Routes with full forecast coverage come before routes with gaps.</li>
          <li>
            Then fewest Severe miles, fewest High miles, lowest average risk, and finally shortest
            drive time.
          </li>
        </ol>
        <p>
          A checkpoint with no forecast is shown as Unknown and never counted as Low. ETAs are
          TomTom drive times with live traffic and do not include required rest breaks.
        </p>
      </div>
    </div>
  )
}
