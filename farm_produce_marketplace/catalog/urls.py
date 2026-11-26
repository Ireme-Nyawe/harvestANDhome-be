from rest_framework.routers import DefaultRouter

from .views import CategoryViewSet, HarvestViewSet, ProductViewSet

router = DefaultRouter()
router.register('categories', CategoryViewSet, basename='category')
router.register('products', ProductViewSet, basename='product')
router.register('harvests', HarvestViewSet, basename='harvest')

urlpatterns = router.urls
