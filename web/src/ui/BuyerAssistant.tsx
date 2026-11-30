import { useEffect, useState } from "react";
import { useLocation } from "react-router";
import { useBuyerProfile } from "../lib/profile";
import { Button, Modal } from "./kit";
import { QuestionBox } from "./QuestionBox";

export function BuyerAssistant() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const { profile } = useBuyerProfile();
  const match = /^\/projects\/(?:listing-)?(-?\d+)$/.exec(location.pathname);
  const listingId = match ? Number(match[1]) : null;
  useEffect(() => { setOpen(false); }, [location.pathname]);
  return <>
    <Button size="sm" onClick={() => setOpen(true)}>Ask PropClue</Button>
    {open && <Modal open wide title={listingId !== null ? "Ask about this project" : "Ask PropClue"} onClose={() => setOpen(false)}>
      <QuestionBox getContext={() => ({ listing_id: listingId, city: listingId === null ? profile?.city ?? "" : "",
        workplace: profile?.workplace ? { lat: profile.workplace.lat, lon: profile.workplace.lon } : null })} />
    </Modal>}
  </>;
}
