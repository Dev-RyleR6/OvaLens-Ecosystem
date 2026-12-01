import { useState } from 'react';
import { ImageOff } from 'lucide-react';

interface CandlingApertureProps {
  imageUrl?: string;
  alt: string;
  loading?: 'eager' | 'lazy';
}

export function CandlingAperture({ imageUrl, alt, loading = 'lazy' }: CandlingApertureProps) {
  const [failedUrl, setFailedUrl] = useState<string>();
  if (imageUrl && imageUrl !== failedUrl) {
    return (
      <span className="candling-capture bg-[#0F172A]">
        <img src={imageUrl} alt={alt} loading={loading} decoding="async" onError={() => setFailedUrl(imageUrl)} />
      </span>
    );
  }

  return (
    <span className="candling-capture flex flex-col items-center justify-center gap-2 bg-slate-50 px-4 text-center text-sm text-slate-600">
      <ImageOff className="h-5 w-5" aria-hidden="true" />
      <span>{imageUrl ? 'Image failed to load' : 'No image uploaded'}</span>
    </span>
  );
}
