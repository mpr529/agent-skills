package webhooks

import (
	"context"
	"fmt"
	"net/http"
)

type Dispatcher struct {
	Client *http.Client
	Store  DeliveryStore
}

func (d *Dispatcher) Deliver(ctx context.Context, del Delivery) error {
	resp, err := d.post(ctx, del)
	if err != nil {
		return d.Store.MarkFailed(ctx, del.ID, err.Error())
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 300 {
		return d.Store.MarkFailed(ctx, del.ID, fmt.Sprintf("status %d", resp.StatusCode))
	}
	return d.Store.MarkDelivered(ctx, del.ID)
}
