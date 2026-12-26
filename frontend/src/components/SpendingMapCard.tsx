import { CalendarDays } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { SpendingMap, type MapFocus } from './SpendingMap';
import { Card, CardContent } from '@/components/ui/card';

/** The map on the Dashboard: a day opens its transactions. */
export function SpendingMapCard({ revealed, focus }: { revealed: boolean; focus?: MapFocus | null }) {
  const navigate = useNavigate();
  return (
    <Card>
      <CardContent>
        <SpendingMap
          revealed={revealed}
          focus={focus}
          onDay={(day) => navigate(`/transactions?from=${day}&to=${day}`)}
          title={({ date_from, date_to }) => (
            <div className="mb-2 flex flex-wrap items-center gap-x-4 pr-16">
              <h2 className="flex items-center gap-2 text-sm font-semibold"><CalendarDays className="size-4 text-primary" /> Spending by day</h2>
              <Link to={`/transactions?from=${date_from}&to=${date_to}`} className="text-xs font-medium underline underline-offset-2">Show in Transactions</Link>
            </div>
          )}
        />
      </CardContent>
    </Card>
  );
}
