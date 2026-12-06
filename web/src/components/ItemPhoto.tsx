import { useState, type ReactNode } from "react";
import { ImageOff } from "lucide-react";
import { safeHttpUrl } from "../lib/url";

/** Photo d'annonce : uniquement http(s), chargement différé, repli si l'image ne charge pas. */
export function ItemPhoto({ src, alt, className = "" }: { src: string | null; alt: string; className?: string }) {
  const url = safeHttpUrl(src);
  const [failed, setFailed] = useState(false);
  if (!url || failed) {
    return (
      <span className={`photo photo-missing ${className}`} role="img" aria-label={`${alt} (photo indisponible)`}>
        <ImageOff size={20} aria-hidden="true" />
      </span>
    );
  }
  return <img className={`photo ${className}`} src={url} alt={alt} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setFailed(true)} />;
}

/** Lien sortant vers l'annonce : http(s) seulement, sans fuite d'opener ni de referrer. */
export function ExternalLink({ href, children, className = "", label }: { href: string; children: ReactNode; className?: string; label?: string }) {
  const url = safeHttpUrl(href);
  if (!url) return <span className={className}>{children}</span>;
  return (
    <a className={className} href={url} target="_blank" rel="noopener noreferrer" aria-label={label}>
      {children}
    </a>
  );
}
