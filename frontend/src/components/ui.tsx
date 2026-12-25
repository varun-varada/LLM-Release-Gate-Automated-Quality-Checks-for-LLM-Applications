import { Slot } from '@radix-ui/react-slot'
import { cva, type VariantProps } from 'class-variance-authority'
import { clsx, type ClassValue } from 'clsx'
import type { ComponentProps } from 'react'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

const button = cva('ui-button inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-semibold', {
  variants: { variant: { primary: 'ui-primary', outline: 'ui-outline', ghost: 'ui-ghost' } },
  defaultVariants: { variant: 'outline' },
})

export function Button({ asChild, className, variant, ...props }: ComponentProps<'button'> &
  VariantProps<typeof button> & { asChild?: boolean }) {
  const Component = asChild ? Slot : 'button'
  return <Component {...props} className={cn(button({ variant }), className)} />
}

export function Card({ className, ...props }: ComponentProps<'section'>) {
  return <section {...props} className={cn('ui-card rounded-xl border', className)} />
}

export function Badge({ className, ...props }: ComponentProps<'span'>) {
  return <span {...props} className={cn('ui-badge inline-flex items-center gap-1.5 rounded-full text-xs font-semibold', className)} />
}
