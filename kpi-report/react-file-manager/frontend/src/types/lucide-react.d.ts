declare module 'lucide-react' {
  import { FC, SVGProps } from 'react';
  
  export interface LucideProps extends Omit<SVGProps<SVGSVGElement>, 'ref'> {
    size?: number | string;
    strokeWidth?: number | string;
  }
  
  type LucideIcon = FC<LucideProps>;
  
  export const Download: LucideIcon;
  export const RefreshCw: LucideIcon;
  export const FolderOpen: LucideIcon;
  export const File: LucideIcon;
  export const Clock: LucideIcon;
  export const Calendar: LucideIcon;
  export const CheckSquare: LucideIcon;
  export const Square: LucideIcon;
  export const Archive: LucideIcon;
}