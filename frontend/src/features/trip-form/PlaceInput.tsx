import { useEffect, useId, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { searchPlaces } from '../../api/client'
import type { Place } from '../../api/schemas'

interface Props {
  label: string
  value: Place | null
  onChange: (place: Place | null) => void
  placeholder: string
  invalid?: boolean
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

/** US place autocomplete (TomTom typeahead through the backend, debounced 300 ms). */
export function PlaceInput({ label, value, onChange, placeholder, invalid }: Props) {
  const id = useId()
  const listId = `${id}-list`
  const [text, setText] = useState(value?.label ?? '')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)

  // Follow the chosen place (pick, swap, example) without wiping text the user is typing:
  // typing clears `value`, and then the text no longer matches the old label.
  const [prevValue, setPrevValue] = useState(value)
  if (value !== prevValue) {
    setPrevValue(value)
    if (value) setText(value.label)
    else if (prevValue && text === prevValue.label) setText('')
  }

  const query = useDebounced(text.trim(), 300)
  const searching = open && query.length >= 3 && query !== value?.label
  const { data: results = [], isFetching, isError } = useQuery({
    queryKey: ['geocode', query.toLowerCase()],
    queryFn: ({ signal }) => searchPlaces(query, signal),
    enabled: searching,
    staleTime: 60 * 60_000,
  })

  const choose = (place: Place) => {
    onChange(place)
    setText(place.label)
    setOpen(false)
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!open || results.length === 0) {
      if (e.key === 'ArrowDown') setOpen(true)
      return
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((a) => Math.min(a + 1, results.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((a) => Math.max(a - 1, 0))
    } else if (e.key === 'Enter') {
      const place = results[active]
      if (place) {
        e.preventDefault()
        choose(place)
      }
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  const showList = searching && (results.length > 0 || (!isFetching && query === text.trim()))

  return (
    <div className="combo">
      <label htmlFor={id} className="visually-hidden">
        {label}
      </label>
      <input
        ref={inputRef}
        id={id}
        className="input"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList ? `${listId}-${active}` : undefined}
        aria-invalid={invalid || undefined}
        autoComplete="off"
        spellCheck={false}
        placeholder={placeholder}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
          setActive(0)
          if (value) onChange(null)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKeyDown}
      />
      {showList && (
        <ul id={listId} role="listbox" className="combo__list">
          {isError && <li className="combo__empty">Place search is unavailable.</li>}
          {!isError && results.length === 0 && <li className="combo__empty">No US places found.</li>}
          {results.map((place, i) => (
            <li
              key={`${place.label}-${place.lat}`}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              className="combo__option"
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(place)}
            >
              {place.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
